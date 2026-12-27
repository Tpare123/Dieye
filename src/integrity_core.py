"""Conservative print copies. Original files are never saved or overwritten."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
ET.register_namespace('w', W[1:-1])
ALLOWED = {'spacing': {'before', 'after', 'line', 'lineRule', 'beforeAutospacing',
                       'afterAutospacing', 'beforeLines', 'afterLines'},
           'sz': {'val'}, 'szCs': {'val'}, 'pgMar': {'left', 'right', 'top', 'bottom'}, 'cols': {'num','space'}}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def targets(src, dst):
    src, dst = Path(src).resolve(), Path(dst).resolve()
    if not src.is_file():
        raise ValueError('Input does not exist')
    report = Path(str(dst) + '.report.json')
    if src == dst or dst.exists() or report.exists():
        raise ValueError('Use a NEW output path; overwriting is disabled')
    dst.parent.mkdir(parents=True, exist_ok=True)
    return src, dst, report


def write_report(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def docx_data(path):
    with zipfile.ZipFile(path) as z:
        if len(z.namelist()) != len(set(z.namelist())):
            raise ValueError('Duplicate ZIP entries')
        return {n: z.read(n) for n in z.namelist()}


def risks(data):
    out = set()
    tags = {'fldChar', 'fldSimple', 'instrText', 'ins', 'del', 'moveFrom', 'moveTo',
            'vanish', 'webHidden', 'object', 'altChunk', 'txbxContent',
            'commentReference', 'documentProtection'}
    for name, payload in data.items():
        if name.startswith('_xmlsignatures/') or name.startswith('word/embeddings/'):
            out.add(name)
        if name.startswith('word/') and name.endswith('.xml'):
            root = ET.fromstring(payload)
            for node in root.iter():
                local = node.tag.split('}')[-1]
                if local in tags or local == 'anchor' or local.endswith('PrChange'):
                    out.add(local)
    return sorted(out)


def signature(root, parent=''):
    """Ignore only legal formatting attributes and empty property scaffolds."""
    name = root.tag
    local = name[len(W):] if name.startswith(W) else ''
    permitted = ((local == 'spacing' and parent == W+'pPr') or
                 (local in ('sz', 'szCs') and parent == W+'rPr') or
                 (local in ('pgMar','cols') and parent == W+'sectPr'))
    attrs = tuple(sorted((k, v) for k, v in root.attrib.items()
                         if not (permitted and k in {W+x for x in ALLOWED[local]})))
    children = tuple(s for child in root if (s := signature(child, name)) is not None)
    if (permitted or local in ('pPr', 'rPr')) and not attrs and not children and not root.text:
        return None
    return name, attrs, root.text, root.tail, children


def verify_docx(src, dst):
    a, b = docx_data(src), docx_data(dst)
    if a.keys() != b.keys():
        raise ValueError('ZIP member set changed')
    for name in a:
        if name == 'word/document.xml':
            if signature(ET.fromstring(a[name])) != signature(ET.fromstring(b[name])):
                raise ValueError('Non-formatting XML content changed')
        elif a[name] != b[name]:
            raise ValueError('Unapproved part changed: ' + name)
    return len(a)


def compact(args):
    src, dst, report = targets(args.input, args.output)
    original_hash = digest(src)
    data = docx_data(src)
    found = risks(data)
    linked=getattr(args,'preserve_fields',False)
    if linked:
        import word_fields
        info=word_fields.inspect(data)
        if not info['fields']:raise ValueError('未找到可核对的域')
        found=[v for v in found if v not in {'fldChar','instrText','fldSimple','documentProtection'}]
    if found:
        raise ValueError('Complex Word content: use original Word export + PDF n-up; ' + ', '.join(found))
    root = ET.fromstring(data['word/document.xml'])
    count = 0
    for p in root.iter(W+'p'):
        prop = p.find(W+'pPr')
        if prop is None:
            prop = ET.Element(W+'pPr')
            p.insert(0, prop)
        spacing = prop.find(W+'spacing')
        if spacing is None:
            spacing = ET.Element(W+'spacing')
            later = {'ind','contextualSpacing','mirrorIndents','suppressOverlap','jc',
                     'textDirection','textAlignment','textboxTightWrap','outlineLvl',
                     'divId','cnfStyle','rPr','sectPr','pPrChange'}
            index = next((i for i,n in enumerate(prop) if n.tag in {W+x for x in later}),len(prop))
            prop.insert(index, spacing)
        for key in ('beforeLines', 'afterLines'):
            spacing.attrib.pop(W+key, None)
        for key, value in dict(before='0', after='0', line=str(round(240*getattr(args,"spacing",1))), lineRule='auto',
                               beforeAutospacing='0', afterAutospacing='0').items():
            spacing.set(W+key, value)
        count += 1
    if linked:
        # Set inherited body sizes on runs in the copy only. Keep field codes,
        # cached results, bookmarks, table geometry and other package parts.
        table_runs={r for t in root.iter(W+'tbl') for r in t.iter(W+'r')}
        for r in root.iter(W+'r'):
            if r in table_runs or r.find(W+'t') is None:continue
            prop=r.find(W+'rPr')
            if prop is None:
                prop=ET.Element(W+'rPr');r.insert(0,prop)
            if prop.find(W+'vertAlign') is not None:continue
            for key in ('sz','szCs'):
                if prop.find(W+key) is None:
                    later={W+x for x in ('highlight','u','effect','bdr','shd','fitText','vertAlign','rtl','cs','em','lang','eastAsianLayout','specVanish','oMath')}
                    if key=='sz':later.add(W+'szCs')
                    pos=next((i for i,n in enumerate(prop) if n.tag in later),len(prop))
                    prop.insert(pos,ET.Element(W+key,{W+'val':str(round(args.min_font*2))}))
    # Only explicit sizes: leave inherited sizes, superscripts and footnotes untouched.
    for prop in root.iter(W+'rPr'):
        for name in ('sz', 'szCs'):
            node = prop.find(W+name)
            if node is not None and node.get(W+'val', '').isdigit():
                old = int(node.get(W+'val'))
                node.set(W+'val', str(min(old, max(round(args.min_font*2), round(old*args.font_scale)))))
    for prop in root.iter(W+'sectPr'):
        if getattr(args,'columns',1)==2:
            col=prop.find(W+'cols')
            if col is None:col=ET.SubElement(prop,W+'cols')
            if len(col) or col.get(W+'equalWidth')=='0':raise ValueError('自定义分栏结构不能自动修改')
            col.set(W+'num','2');col.set(W+'space','300')
        mar = prop.find(W+'pgMar')
        if mar is not None:
            if linked:
                width=getattr(args,'body_width',None)
                size=prop.find(W+'pgSz')
                if width and size is not None:
                    side=(int(size.get(W+'w'))-round(width*20))//2
                    for edge in ('left','right'):
                        if side>int(mar.get(W+edge,'0')):mar.set(W+edge,str(side))
                continue
            # Header/footer geometry retained: only horizontal margins by default.
            for side in ('left', 'right'):
                val = mar.get(W+side)
                if val and val.isdigit():
                    mar.set(W+side, str(min(int(val), round(args.margin_mm/25.4*1440))))
    payload = ET.tostring(root, encoding='utf-8', xml_declaration=True)
    # ElementTree can drop prefix declarations used inside mc:Ignorable values.
    # Retain original namespace declarations on root for OOXML compatibility.
    declarations = dict(re.findall(rb'xmlns:([\w]+)="([^"]+)"', data['word/document.xml']))
    opening = payload.index(b'>', payload.index(b'<', payload.index(b'?>')+2))
    extra = b''.join(b' xmlns:'+k+b'="'+v+b'"' for k,v in declarations.items()
                     if b'xmlns:'+k+b'=' not in payload[:opening])
    payload = payload[:opening] + extra + payload[opening:]
    with tempfile.TemporaryDirectory(dir=dst.parent) as tmp:
        candidate = Path(tmp)/'candidate.docx'
        with zipfile.ZipFile(src) as zin, zipfile.ZipFile(candidate, 'w') as zout:
            for info in zin.infolist():
                zout.writestr(info, payload if info.filename == 'word/document.xml' else data[info.filename])
        checked = verify_docx(src, candidate)
        if digest(src) != original_hash:
            raise ValueError('Original hash changed')
        candidate.rename(dst)
    result = dict(status='structure_verified_render_required', input=str(src), output=str(dst),
                  input_sha256=original_hash, output_sha256=digest(dst), checked_zip_members=checked,
                  formatted_paragraphs=count, page_count='requires Word export',
                  note='Render both documents and inspect all pages before delivery.')
    write_report(report, result)
    return result


def pdf(args):
    import pymupdf as fitz
    from PIL import Image, ImageChops, ImageStat
    src, dst, report = targets(args.input, args.output)
    previews = Path(str(dst)+'.preview')
    if previews.exists():
        raise ValueError('Preview folder exists; use a new output path')
    original_hash = digest(src)
    source = fitz.open(src)
    if source.needs_pass or source.page_count == 0:
        raise ValueError('Encrypted or empty PDF')
    if source.embfile_count() or source.get_ocgs():
        raise ValueError('Attachments or optional layers require separate content review')
    for p in source:
        if list(p.annots() or []) or list(p.widgets() or []):
            raise ValueError(f'Page {p.number+1}: annotations/forms require separate content review')
        if p.cropbox != p.mediabox or p.mediabox.x0 != 0 or p.mediabox.y0 != 0:
            raise ValueError(f'Page {p.number+1}: crop/media boxes need manual normalization')
    cols, rows = {1:(1,1), 2:(2,1), 4:(2,2)}[args.nup]
    width, height = (842,595) if args.nup == 2 else (595,842)
    margin = args.margin_mm*72/25.4
    gap = 6
    cw, ch = (width-2*margin-(cols-1)*gap)/cols, (height-2*margin-(rows-1)*gap)/rows
    result = dict(status='checking', input=str(src), output=str(dst), input_sha256=original_hash,
                  source_pages=len(source), nup=args.nup, paper='A4', pages=[],
                  limitations=['Print appearance only; interactive links/bookmarks not preserved.',
                               'Image similarity has tolerance; inspect every preview for readability.'])
    out = fitz.open()
    original = fitz.open(src)
    for i, p in enumerate(source):
        if p.rotation:
            p.remove_rotation()
        if i % args.nup == 0:
            page = out.new_page(width=width, height=height)
        cell = i % args.nup
        x, y = margin+(cell%cols)*(cw+gap), margin+(cell//cols)*(ch+gap)
        scale = min(cw/p.rect.width, ch/p.rect.height)
        spans = [s for b in p.get_text('dict')['blocks'] if 'lines' in b
                 for l in b['lines'] for s in l['spans'] if s['text'].strip()]
        minimum = min((s['size']*scale for s in spans), default=None)
        if minimum is not None and minimum < args.min_font:
            raise ValueError(f'Page {i+1}: effective minimum font {minimum:.2f} pt < {args.min_font}; try fewer pages per sheet')
        rect = fitz.Rect(x+(cw-p.rect.width*scale)/2, y+(ch-p.rect.height*scale)/2,
                         x+(cw+p.rect.width*scale)/2, y+(ch+p.rect.height*scale)/2)
        # An empty source page must still have its position, even without a content stream.
        if p.get_contents():
            page.show_pdf_page(rect, source, i)
        result['pages'].append(dict(source_page=i+1, output_page=len(out), rect=list(rect),
                                    scale=scale, effective_min_font_pt=minimum,
                                    scanned_or_no_text=not bool(spans)))
    with tempfile.TemporaryDirectory(dir=dst.parent) as tmp:
        candidate = Path(tmp)/'candidate.pdf'
        out.save(candidate, garbage=4, deflate=True)
        out.close()
        check = fitz.open(candidate)
        if len(check) != math.ceil(len(source)/args.nup):
            raise ValueError('Output page count mismatch')
        failures = []
        for i, mapping in enumerate(result['pages']):
            p = check[mapping['output_page']-1]
            rect = fitz.Rect(mapping['rect'])
            atext = Counter(c for c in source[i].get_text() if not c.isspace())
            btext = Counter(c for c in p.get_text(clip=rect) if not c.isspace())
            mapping['text_characters_equal'] = atext == btext
            a = original[i].get_pixmap(matrix=fitz.Matrix(1,1), alpha=False)
            b = p.get_pixmap(matrix=fitz.Matrix(1/mapping['scale'],1/mapping['scale']), clip=rect, alpha=False)
            ai = Image.frombytes('RGB', (a.width,a.height), a.samples)
            bi = Image.frombytes('RGB', (b.width,b.height), b.samples).resize(ai.size)
            # Blur tolerates subpixel placement while retaining glyph-level structure.
            from PIL import ImageFilter
            diff = ImageChops.difference(ai.filter(ImageFilter.GaussianBlur(0.6)),
                                         bi.filter(ImageFilter.GaussianBlur(0.6)))
            score = sum(ImageStat.Stat(diff).mean)/3/255
            mapping['render_mean_difference'] = round(score, 6)
            if atext != btext or score > 0.025:
                failures.append(i+1)
        result['output_pages'] = len(check)
        result['reduction_percent'] = round(100*(1-len(check)/len(source)),2)
        result['input_unchanged'] = digest(src) == original_hash
        if failures or not result['input_unchanged']:
            result.update(status='failed', failed_source_pages=failures)
            write_report(report, result)
            raise ValueError('Integrity check failed; report saved, output not published')
        previews.mkdir()
        for i, p in enumerate(check):
            p.get_pixmap(matrix=fitz.Matrix(1.5,1.5), alpha=False).save(previews/f'page-{i+1:04}.png')
        check.close()
        source.close()
        original.close()
        candidate.rename(dst)
    result.update(status='automatic_checks_passed_visual_review_required', output_sha256=digest(dst),
                  preview_directory=str(previews))
    write_report(report,result)
    return result


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('pdf', help='Full-page A4 n-up PDF, with text/render checks')
    p.add_argument('input'); p.add_argument('output')
    p.add_argument('--nup', type=int, choices=[1,2,4], default=2)
    p.add_argument('--margin-mm', type=float, default=8)
    p.add_argument('--min-font', type=float, default=7)
    p = sub.add_parser('compact-docx', help='Conservative format-only OOXML editing')
    p.add_argument('input'); p.add_argument('output')
    p.add_argument('--font-scale', type=float, default=0.9)
    p.add_argument('--min-font', type=float, default=9)
    p.add_argument('--margin-mm', type=float, default=15)
    p = sub.add_parser('inspect-docx'); p.add_argument('input')
    p = sub.add_parser('verify-docx'); p.add_argument('input'); p.add_argument('output')
    args = parser.parse_args()
    if hasattr(args,'margin_mm') and not 5 <= args.margin_mm <= 40:
        parser.error('margin-mm must be 5..40')
    if hasattr(args,'min_font') and not 3 <= args.min_font <= 30:
        parser.error('min-font must be 3..30')
    if hasattr(args,'font_scale') and not 0.5 <= args.font_scale <= 1:
        parser.error('font-scale must be 0.5..1')
    try:
        if args.command == 'pdf': result = pdf(args)
        elif args.command == 'compact-docx': result = compact(args)
        elif args.command == 'verify-docx': result = {'checked_zip_members':verify_docx(args.input,args.output)}
        else: result = {'risks':risks(docx_data(args.input)), 'sha256':digest(args.input)}
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except Exception as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        sys.exit(2)


if __name__ == '__main__':
    main()
