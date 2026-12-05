#!/usr/bin/env python3
"""Turn a LaTeX paper into a blog post page, keeping the text word for word.

Usage (run from the repo root):
    python3 tools/paper_to_post.py path/to/main.tex my-post-slug 2026-05-12 "optional subtitle"

Writes media/<slug>.html and media/<slug>/ (figures, shrunk for the web), then prints
the <li> to paste into blog.html. Needs pandoc and ffmpeg on the PATH.
"""
import datetime, html, os, re, subprocess, sys, tempfile

MAX_PHOTO_WIDTH = 1400      # opaque images wider than this are scaled down
JPEG_OVER_BYTES = 400_000   # opaque PNGs bigger than this become JPEGs
ROMAN = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X']


def run(*cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def run_stdin(text, *cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, input=text).stdout


def plain(fragment):
    """Strip tags (and math) from an HTML fragment, for alt text."""
    fragment = re.sub(r'<math.*?</math>', '', fragment, flags=re.S)
    return html.escape(html.unescape(re.sub(r'<[^>]+>', '', fragment)).strip(), quote=True)


def braced(text, start):
    """Return the contents of the {...} group that opens at text[start]."""
    depth = 0
    for i in range(start, len(text)):
        depth += (text[i] == '{') - (text[i] == '}')
        if depth == 0:
            return text[start + 1:i]
    raise ValueError('unbalanced braces')


def tex_inline(snippet):
    """Convert a short piece of LaTeX (a caption) to inline HTML."""
    out = run_stdin(snippet, 'pandoc', '-f', 'latex', '-t', 'html', '--mathml', '--wrap=none').strip()
    return re.sub(r'^<p>(.*)</p>$', r'\1', out, flags=re.S)


FIGURE_BLOCK = re.compile(
    r'\\begin\{figure\*?\}.*?\\end\{figure\*?\}'
    r'|\\begin\{center\}(?:(?!\\end\{center\}).)*?\\captionof\{figure\}.*?\\end\{center\}', re.S)
SUB_BLOCK = re.compile(r'\\begin\{(subfigure|minipage)\}.*?\\end\{\1\}', re.S)
GRAPHIC = re.compile(r'\\include(?:graphics|svg)(?:\[([^\]]*)\])?\{([^}]*)\}')


def graphic(text):
    """The first image in a piece of LaTeX, as (file, rotation angle in degrees, has a height= option)."""
    m = GRAPHIC.search(text)
    options = m.group(1) or ''
    angle = re.search(r'angle\s*=\s*(-?\d+)', options)
    return m.group(2), int(angle.group(1)) % 360 if angle else 0, 'height' in options


def parse_figure(block):
    """Pull the images, sub-captions, caption and labels out of one LaTeX figure."""
    block = re.sub(r'(?<!\\)%.*', '', block)
    block = block.replace(r'\endminipage', r'\end{minipage}')           # plain-TeX spelling
    block = re.sub(r'\\minipage(?=\s*\{)', r'\\begin{minipage}', block)
    def caption_in(text):
        m = re.search(r'\\caption(?:of\{figure\})?\s*(?=\{)', text)
        return braced(text, m.end()) if m else ''
    subs = [m.group(0) for m in SUB_BLOCK.finditer(block) if GRAPHIC.search(m.group(0))]
    if len(subs) < 2:                       # one image, possibly wrapped in a minipage
        src, angle, _ = graphic(block)
        return {'images': [(src, '', angle)], 'caption': caption_in(block),
                'labels': re.findall(r'\\label\{(.*?)\}', block)}
    images = []
    for i, sub in enumerate(subs):
        if sub.startswith(r'\begin{subfigure}'):
            text = f'({chr(97 + i)}) ' + caption_in(sub)     # subcaption adds the (a), (b) itself
        else:                                                 # minipage: the text typed under the image
            text = sub[GRAPHIC.search(sub).end():sub.rindex(r'\end{minipage}')]
            text = re.sub(r'\\\\(\[[^\]]*\])?|\\par\b|\\scriptsize\b|\\small\b|\\centering\b|\\end\{center\}', ' ', text)
        src, angle, _ = graphic(sub)
        images.append((src, ' '.join(text.split()), angle))
    outer = SUB_BLOCK.sub('', block)
    return {'images': images, 'caption': caption_in(outer), 'labels': re.findall(r'\\label\{(.*?)\}', outer),
            'sub_labels': [re.findall(r'\\label\{(.*?)\}', sub) for sub in subs],
            # images given an explicit height= sit side by side at one shared height
            'same_height': all(graphic(sub)[2] for sub in subs)}


def image_size(path):
    w, h = run('ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
               'stream=width,height', '-of', 'csv=p=0', path).strip().split(',')[:2]
    return int(w), int(h)


def convert_image(src_path, out_dir, angle=0):
    """Copy one figure into out_dir at a web-friendly size; return its new file name.

    `angle` is LaTeX's angle= option (degrees counter-clockwise), applied to the pixels.
    """
    base, ext = os.path.splitext(os.path.basename(src_path))
    base, ext = re.sub(r'\s+', '-', base.strip()), ext.lower()
    if ext == '.svg':
        name = base + ext
    else:
        pix_fmt = run('ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                      'stream=pix_fmt', '-of', 'csv=p=0', src_path).strip()
        opaque = 'a' not in pix_fmt
        big = os.path.getsize(src_path) > JPEG_OVER_BYTES or image_size(src_path)[0] > MAX_PHOTO_WIDTH
        rotate = {90: 'transpose=2,', 180: 'hflip,vflip,', 270: 'transpose=1,'}.get(angle, '')
        if (opaque and big) or rotate:
            name = base + ('.jpg' if opaque else '.png')
            run('ffmpeg', '-v', 'error', '-y', '-noautorotate', '-i', src_path, '-vf',
                f"{rotate}scale='min({MAX_PHOTO_WIDTH},iw)':-2", '-q:v', '3', os.path.join(out_dir, name))
            return name
        name = base + ext
    with open(src_path, 'rb') as f, open(os.path.join(out_dir, name), 'wb') as g:
        g.write(f.read())
    return name


def number_headings(body):
    """Number sections the way IEEE papers do: I, II, ... and A, B, ... within each."""
    counts = {'section': 0, 'sub': 0}
    def heading(m):
        level, attrs, text = m.group(1), m.group(2), m.group(3)
        if 'unnumbered' in attrs:
            return m.group(0)
        if level == '2':
            counts['section'] += 1
            counts['sub'] = 0
            label = ROMAN[counts['section'] - 1]
        else:
            counts['sub'] += 1
            label = chr(64 + counts['sub'])
        return f'<h{level}{attrs}>{label}. {text}</h{level}>'
    return re.sub(r'<h([23])([^>]*)>(.*?)</h\1>', heading, body, flags=re.S)


def main(tex_path, slug, date, subtitle=None):
    when = datetime.date.fromisoformat(date)
    pretty_date = f'{when:%B} {when.day}, {when.year}'
    tex_dir = os.path.dirname(os.path.abspath(tex_path))
    tex = open(tex_path).read()

    bib_keys = re.findall(r'\\bibitem\{(.*?)\}', tex)
    table_captions = [re.search(r'\\caption\{(.*?)\}\s*$', t, re.M).group(1)
                      for t in re.findall(r'\\begin\{table\*?\}.*?\\end\{table\*?\}', tex, re.S)]
    table_labels = re.findall(r'\\begin\{table\*?\}.*?\\label\{(.*?)\}', tex, re.S)

    # pandoc swallows a number that directly follows \hfill or \quad, so shield it first
    tex = re.sub(r'\\hfill\b\s*', '~~~~', tex)
    tex = re.sub(r'\\(q?quad)\b(?!\{)', r'\\\1{}', tex)
    tex = re.sub(r'\\hspace\*?\{[^}]*\}', '', tex)

    # pandoc loses captions on sub-figures and \captionof, so figures are parsed here
    # and swapped for a token that is replaced with our own HTML afterwards
    title_note = ''
    thanks = re.search(r'\\thanks\s*(?=\{)', tex)
    if thanks:
        note = braced(tex, thanks.end())
        title_note = tex_inline(note)
        tex = tex[:thanks.start()] + tex[thanks.end() + len(note) + 2:]

    figures = []
    def take_figure(m):
        figures.append(parse_figure(m.group(0)))
        return f'\n\nFIGURETOKEN{len(figures)}X\n\n'
    tex = FIGURE_BLOCK.sub(take_figure, tex)

    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, 'in.tex'), 'w') as f:
            f.write(tex)
        with open(os.path.join(tmp, 't.html'), 'w') as f:
            f.write('$title$\n<!--SPLIT-->\n$abstract$\n<!--SPLIT-->\n$body$\n')
        out = run('pandoc', '-f', 'latex', '-t', 'html', '--mathml', '--wrap=none', '-s',
                  '--template', os.path.join(tmp, 't.html'), os.path.join(tmp, 'in.tex'))
    title, abstract, body = (part.strip() for part in out.split('<!--SPLIT-->'))
    title = re.sub(r'(\s*<br ?/?>\s*)+$', '', title)

    # --- citations and bibliography: [n] in the order the paper lists its references
    number = {key: i for i, key in enumerate(bib_keys, 1)}
    def cite(m):
        nums = sorted(number[k] for k in m.group(1).split())
        return '[' + ', '.join(f'<a href="#ref-{n}">{n}</a>' for n in nums) + ']'
    body = re.sub(r'<span class="citation"\s+data-cites="([^"]*)"></span>', cite, body)

    refs_html = ''
    bib = re.search(r'<div class="thebibliography">(.*?)</div>\s*$', body, re.S)
    if bib:
        entries = re.findall(r'<p>(.*?)</p>', bib.group(1), re.S)
        entries = [e for e in entries if not re.fullmatch(r'<span>\d+</span>', e.strip())]  # \begin{thebibliography}{00}
        assert len(entries) == len(bib_keys), (len(entries), len(bib_keys))
        refs_html = '<hr>\n<h2 id="references">References</h2>\n' + '\n'.join(
            f'<p id="ref-{i}">[{i}] {e.strip()}</p>' for i, e in enumerate(entries, 1))
        body = body[:bib.start()]
    abstract = re.sub(r'<span class="citation"\s+data-cites="([^"]*)"></span>', cite, abstract)

    # --- figures: copy images, number captions, lay out sub-figures as a grid
    media_dir = os.path.join('media', slug)
    os.makedirs(media_dir, exist_ok=True)
    def image(src, alt, angle):
        """Copy the image in; return its <img> tag and its width/height ratio."""
        stem = os.path.splitext(src)[0]
        candidates = [stem + '.png'] if src.lower().endswith('.svg') else []   # prefer a PNG twin of an SVG
        candidates += [src + e for e in ('', '.png', '.jpg', '.jpeg', '.pdf')]
        path = next(p for p in (os.path.join(tex_dir, c) for c in candidates) if os.path.isfile(p))
        name = convert_image(path, media_dir, angle)
        w, h = (1, 1) if name.endswith('.svg') else image_size(os.path.join(media_dir, name))
        return f'<img src="{slug}/{name}" alt="{alt}" loading="lazy">', round(w / h, 3)

    label_to_fig = {}
    for n, fig in enumerate(figures, 1):
        cap_html = tex_inline(fig['caption'])
        label_to_fig.update({label: str(n) for label in fig['labels']})
        if len(fig['images']) == 1:
            src, _, angle = fig['images'][0]
            fig_html = (f'<figure id="fig-{n}">\n  {image(src, plain(cap_html), angle)[0]}\n'
                        f'  <figcaption>Fig. {n}. {cap_html}</figcaption>\n</figure>')
        else:
            cells = []
            for i, (src, sub, angle) in enumerate(fig['images']):
                sub_html = tex_inline(sub) if sub else ''
                label_to_fig.update({label: f'{n}{chr(97 + i)}' for label in fig['sub_labels'][i]})
                img, ratio = image(src, plain(sub_html or cap_html), angle)
                # flex-grow = width/height, so every image in the row ends up the same height
                grow = f' style="flex-grow: {ratio}"' if fig['same_height'] else ''
                sub_cap = f'\n  <figcaption>{sub_html}</figcaption>' if sub_html else ''
                cells.append(f'<figure{grow}>\n  {img}{sub_cap}\n</figure>')
            cols = ' same-height' if fig['same_height'] else ' cols-3' if len(cells) == 3 else ''
            fig_html = (f'<div class="figure-grid{cols}" id="fig-{n}">\n' + '\n'.join(cells) + '\n</div>\n'
                        f'<p class="figure-grid-caption">Fig. {n}. {cap_html}</p>')
        token = f'<p>FIGURETOKEN{n}X</p>'
        assert body.count(token) == 1, token
        body = body.replace(token, fig_html)

    # --- cross-references: "Figure 4", "Table I"
    table_number = {label: ROMAN[i] for i, label in enumerate(table_labels)}
    def ref(m):
        label = m.group(1)
        if label in table_number:
            return f'<a href="#table-{table_number[label]}">{table_number[label]}</a>'
        if label in label_to_fig:
            return f'<a href="#fig-{label_to_fig[label]}">{label_to_fig[label]}</a>'
        return m.group(2)
    body = re.sub(r'<a href="#[^"]*"\s+data-reference-type="ref"\s+data-reference="([^"]*)">(.*?)</a>', ref, body)

    # --- tables: caption on top, clean header rows, scroll sideways on small screens
    tcount = [0]
    def table(m):
        t = re.sub(r'\s(style|class)="[^"]*"', '', m.group(1))
        t = re.sub(r'<caption>.*?</caption>\s*', '', t, flags=re.S)
        t = re.sub(r'(?:<span>\d+-\d+</span>(?:\(lr\))?)+\s*', '', t)        # leftover \cmidrule arguments
        t = re.sub(r'</thead>\s*<tbody>\s*(<tr>.*?</tr>)', lambda r: re.sub(r'<(/?)td', r'<\1th', r.group(1)) + '\n</thead>\n<tbody>', t, count=1, flags=re.S) \
            if 'colspan' in t.split('</thead>')[0] else t
        roman = ROMAN[tcount[0]]
        cap = table_captions[tcount[0]] if tcount[0] < len(table_captions) else ''
        tcount[0] += 1
        return (f'<p class="table-caption" id="table-{roman}">Table {roman}. {html.escape(cap)}</p>\n'
                f'<div class="table-scroll">\n{t}\n</div>')
    body = re.sub(r'(?:<div (?:class="table\*?"|id="[^"]*")>\s*)?(?:<div class="center">\s*)?(<table>.*?</table>)(?:\s*</div>)?(?:\s*</div>)?', table, body, flags=re.S)

    # --- small cleanups: keywords line, heading levels (the page title is the only h1)
    body = re.sub(r'<div class="IEEEkeywords">\s*<p>(.*?)</p>\s*</div>',
                  r'<p class="post-keywords"><em>Index Terms</em>: \1</p>', body, flags=re.S)
    for level in (3, 2, 1):
        body = re.sub(rf'<(/?)h{level}\b', rf'<\1h{level + 1}', body)
    body = number_headings(body)
    body = re.sub(r'<a href="([^"]*)"\s+class="uri">', r'<a href="\1">', body)

    abstract_html = ''
    if abstract:
        first, rest = abstract.split('<p>', 1)
        abstract_html = f'<div class="post-abstract">\n{first}<p><strong>Abstract.</strong> {rest}\n</div>\n'

    subtitle_html = f'\n      <p class="post-subtitle">{html.escape(subtitle)}</p>' if subtitle else ''
    note_html = f'      <p class="post-note">{title_note}</p>\n' if title_note else ''
    note_html = re.sub(r'<a href="([^"]*)"\s+class="uri">', r'<a href="\1">', note_html)
    content = '\n'.join(('      ' + line) if line.strip() else line
                        for line in (abstract_html + body.strip() + '\n' + refs_html).split('\n'))
    page = f'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{plain(title)} – Lucy Cai</title>
  <link rel="stylesheet" href="../styles.css" />
  <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
</head>
<body>
  <header id="navbar-placeholder"></header>
  <script src="../nav.js"></script>

  <main class="content">
    <article class="post">
      <h1>{title}</h1>{subtitle_html}
      <p class="post-date"><time datetime="{date}">{pretty_date}</time></p>
{note_html}
{content}
    </article>
  </main>
</body>
</html>
'''
    with open(os.path.join('media', slug + '.html'), 'w') as f:
        f.write(page)
    print(f'wrote media/{slug}.html and {media_dir}/ ({len(figures)} figures, {tcount[0]} tables, {len(bib_keys)} references)')
    print('Add this to blog.html (newest first):')
    print(f'      <li>\n        <a href="media/{slug}.html">{title}</a>\n        <time datetime="{date}">{pretty_date}</time>\n      </li>')


if __name__ == '__main__':
    if len(sys.argv) not in (4, 5):
        sys.exit(__doc__)
    main(*sys.argv[1:])
