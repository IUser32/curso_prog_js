import html
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
BASE_CSS = [("*", ["box-sizing: border-box"]),
            ("body", ["margin: 24px", "font-family: system-ui, -apple-system, \"Segoe UI\", Roboto, sans-serif", "line-height: 1.6", "color: #1f2430"])]


def partir(texto, sep):
    partes, nivel, comilla, actual = [], 0, None, ""
    for c in texto:
        if comilla:
            actual += c
            if c == comilla:
                comilla = None
            continue
        if c in "\"'":
            comilla = c
        elif c in "([":
            nivel += 1
        elif c in ")]":
            nivel -= 1
        if c == sep and nivel == 0:
            partes.append(actual)
            actual = ""
        else:
            actual += c
    partes.append(actual)
    return [p.strip() for p in partes if p.strip()]


def parsear_css(texto):
    reglas, i = [], 0
    while i < len(texto):
        a = texto.find("{", i)
        if a < 0:
            break
        cab = texto[i:a].strip()
        nivel, j = 1, a + 1
        while nivel:
            if texto[j] == "{":
                nivel += 1
            elif texto[j] == "}":
                nivel -= 1
            j += 1
        cuerpo = texto[a + 1:j - 1]
        if cab.startswith("@") and not cab.startswith(("@font-face", "@property")) and "{" in cuerpo:
            reglas.append(("bloque", cab, parsear_css(cuerpo)))
        else:
            reglas.append(("regla", cab, partir(cuerpo, ";")))
        i = j
    return reglas


def adaptar_selector(sel, sid, clases_html, etiquetas_html):
    if f"#{sid}" in sel:
        sel = re.sub(rf"#{sid}(?=[:.\[])", "body", sel)
        sel = re.sub(rf"#{sid}\s+", "", sel)
        sel = re.sub(rf"#{sid}\b", "body", sel)
        return None if "#ej-" in sel else sel
    if "#ej-" in sel:
        return None
    de_resultado = re.match(r"(\.leccion-contenido\s+)?\.resultado\s+", sel)
    if de_resultado:
        return sel[de_resultado.end():]
    limpio = re.sub(r":not\([^)]*\)", "", sel)
    clases = re.findall(r"\.([\w-]+)", limpio)
    ids = re.findall(r"#([\w-]+)", limpio)
    if clases or ids:
        return sel if all(c in clases_html for c in clases + ids) else None
    etiquetas = re.findall(r"(?:^|[\s>+~(,])([a-z][a-z0-9]*)\b", sel)
    if etiquetas and all(e in etiquetas_html for e in etiquetas):
        return sel
    return None


def filtrar(reglas, sid, clases_html, etiquetas_html):
    salida = []
    for tipo, cab, cont in reglas:
        if tipo == "bloque":
            if cab.startswith("@keyframes"):
                continue
            hijos = filtrar(cont, sid, clases_html, etiquetas_html)
            if hijos:
                salida.append(("bloque", cab, hijos))
        elif not cab.startswith("@"):
            sels = [s for s in (adaptar_selector(x, sid, clases_html, etiquetas_html) for x in partir(cab, ",")) if s]
            if sels:
                salida.append(("regla", sels, cont))
    return salida


def keyframes_y_property(reglas, texto_css):
    extra = []
    for tipo, cab, cont in reglas:
        if cab.startswith("@keyframes"):
            nombre = cab.split()[1]
            if re.search(rf"\b{re.escape(nombre)}\b", texto_css):
                extra.append((tipo, cab, cont))
        elif cab.startswith("@property"):
            nombre = cab.split()[1]
            if nombre in texto_css:
                extra.append((tipo, cab, cont))
    return extra


def escribir_css(reglas, sangria=""):
    bloques = []
    for tipo, cab, cont in reglas:
        if tipo == "bloque":
            bloques.append(f"{sangria}{cab} {{\n" + escribir_css(cont, sangria + "    ") + f"\n{sangria}}}")
        else:
            sel = cab if isinstance(cab, str) else (",\n" + sangria).join(cab)
            decl = "".join(f"{sangria}    {d};\n" for d in cont)
            bloques.append(f"{sangria}{sel} {{\n{decl}{sangria}}}")
    return "\n\n".join(bloques)


def div_interior(texto, inicio):
    a = texto.index(">", inicio) + 1
    nivel, i = 1, a
    patron = re.compile(r"<div\b|</div>")
    while nivel:
        m = patron.search(texto, i)
        nivel += 1 if m.group() == "<div" else -1
        i = m.end()
    return texto[a:m.start()]


def desindentar(texto):
    lineas = [l.rstrip() for l in texto.strip("\n").splitlines()]
    while lineas and not lineas[0].strip():
        lineas.pop(0)
    while lineas and not lineas[-1].strip():
        lineas.pop()
    margen = min((len(l) - len(l.lstrip()) for l in lineas if l.strip()), default=0)
    primera = lineas[0].lstrip() if lineas else ""
    resto = [l[margen:] for l in lineas[1:]]
    if lineas and len(lineas[0]) - len(lineas[0].lstrip()) < margen:
        return "\n".join([primera] + resto)
    return "\n".join([l[margen:] for l in lineas])


def sangrar(texto, n):
    return "\n".join((" " * n + l) if l.strip() else "" for l in texto.splitlines())


def normal(t):
    return re.sub(r"\s+", " ", t).strip()


def procesar(nombre):
    ruta = RAIZ / f"{nombre}.html"
    pagina = ruta.read_text()
    pagina = re.sub(r"\n\s*<details class=\"codigo-completo\">.*?</details>", "", pagina, flags=re.S)
    css_ruta = RAIZ / "css" / f"{nombre}.css"
    js_ruta = RAIZ / "js" / f"{nombre}.js"
    css_texto = css_ruta.read_text().replace('url("../', 'url("') if css_ruta.exists() else ""
    js_texto = normal(js_ruta.read_text()) if js_ruta.exists() else ""
    reglas = parsear_css(css_texto)
    fuentes = re.findall(r'<link[^>]+fonts\.googleapis[^>]+>', pagina.split("</head>")[0])

    def reemplazar(sid, cuerpo):
        if 'class="consola"' in cuerpo or 'class="resultado' not in cuerpo:
            return cuerpo
        pos = cuerpo.index('class="resultado')
        pos = cuerpo.rindex("<div", 0, pos)
        html_ej = desindentar(div_interior(cuerpo, pos))
        extra_clases = re.match(r'<div class="resultado\s*([^"]*)"', cuerpo[pos:]).group(1).strip()
        if extra_clases:
            html_ej = f'<div class="{extra_clases}">\n' + sangrar(html_ej, 4) + "\n</div>"
        js_ej = []
        for p in re.findall(r"<pre>(.*?)</pre>", cuerpo, flags=re.S):
            t = html.unescape(p)
            if js_texto and len(normal(t)) > 20 and normal(t) in js_texto and "<" not in t.split("\n")[0][:1]:
                js_ej.append(t.strip("\n"))
        clases_html = set(re.findall(r'id="([^"]+)"', html_ej)) | set(re.findall(r"[\w-]+", "\n".join(js_ej))) | set(c for grupo in re.findall(r'class="([^"]+)"', html_ej) for c in grupo.split())
        etiquetas_html = set(re.findall(r"<([a-z][a-z0-9]*)", html_ej))
        propias = filtrar(reglas, sid, clases_html, etiquetas_html)
        css_ej = escribir_css(propias)
        extra = keyframes_y_property(reglas, css_ej)
        todas = [("regla", s, d) for s, d in BASE_CSS] + extra + propias
        css_final = escribir_css(todas)
        titulo = re.sub(r"<[^>]+>", "", re.search(r"<h2>(.*?)</h2>", cuerpo, flags=re.S).group(1))
        doc = ["<!DOCTYPE html>", '<html lang="es">', "<head>", '    <meta charset="UTF-8">',
               '    <meta name="viewport" content="width=device-width, initial-scale=1.0">',
               f"    <title>{html.unescape(titulo)}</title>"]
        familias = re.findall(r"font-family:\s*\"?([A-Z][\w ]+?)\"?[,;]", css_final + ";")
        for f in fuentes:
            if any(fam.replace(" ", "+") in f for fam in familias):
                doc.append("    " + f.strip())
        doc += ["    <style>", sangrar(css_final, 8), "    </style>", "</head>", "<body>", sangrar(html_ej, 4)]
        if js_ej:
            doc += ["    <script>", sangrar("\n\n".join(js_ej), 8), "    </script>"]
        doc += ["</body>", "</html>"]
        bloque = ('\n            <details class="codigo-completo">\n'
                  '                <summary>Ver ejemplo completo</summary>\n'
                  '                <p>Copia este código en un archivo nuevo <code>.html</code> y ábrelo en el navegador: se verá igual que el resultado de arriba.</p>\n'
                  "<pre>" + html.escape("\n".join(doc), quote=False) + "</pre>\n"
                  "            </details>")
        return cuerpo + bloque

    etiqueta = re.compile(r"<section\b|</section>")
    trozos, i = [], 0
    for m in re.finditer(r'<section id="(ej-[^"]+)" class="ejemplo">', pagina):
        if m.start() < i:
            continue
        nivel, j = 1, m.end()
        while nivel:
            t = etiqueta.search(pagina, j)
            nivel += 1 if t.group() == "<section" else -1
            j = t.end()
        cuerpo = pagina[m.end():t.start()].rstrip()
        trozos += [pagina[i:m.end()], reemplazar(m.group(1), cuerpo)]
        i = m.end() + len(cuerpo)
    trozos.append(pagina[i:])
    nueva = "".join(trozos)
    ruta.write_text(nueva)
    print(nombre, nueva.count('<details class="codigo-completo">'), "ejemplos completos")


nombres = sys.argv[1:] or sorted(p.stem for p in RAIZ.glob("[0-2][0-9]-*.html") if not p.stem.startswith("27"))
for n in nombres:
    procesar(n)
