"""Převede feed pro Heureku na produktový feed pro ChatGPT Ads (OpenAI) ve formátu TSV.
Výstup: public/openai-feed.tsv
Feed se přepočítá jednou za 6 hodin; mezi tím se jen zkopíruje poslední zveřejněná verze,
aby se zbytečně často nestahoval velký feed Heureky.
Když se něco nepovede, použije se poslední zveřejněná verze (feed na webu nezmizí)."""
import os, re, sys, json, time, html, urllib.request, datetime

HEUREKA = os.environ.get('HEUREKA_URL') or 'https://www.kvalitnirukavice.cz/fotky9964/xml/heureka_cz.xml'
STARY   = os.environ.get('PAGES_URL', 'https://hdiuashdiuashiud.github.io/dbfjhsdbhjfsd') + '/openai-feed.tsv'
CIL     = 'public/openai-feed.tsv'
PRODEJCE, ZNACKA = 'NAPA Dobříš', 'NAPA Dobříš'
SLOUPCE = ['item_id','title','description','url','brand','seller_name','image_url','additional_image_urls',
           'availability','price','condition','gtin','target_countries','store_country',
           'group_id','listing_has_variations','variant_dict','is_ads_eligible']

def stahni(url, timeout=180):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def pouzij_stary(duvod):
    print('Používám poslední zveřejněný feed:', duvod, flush=True)
    try:
        data = stahni(STARY, 60)
        if data.count(b'\n') < 100: raise ValueError('starý feed je prázdný')
        os.makedirs('public', exist_ok=True); open(CIL, 'wb').write(data)
        print('OK – zkopírováno', data.count(b'\n') - 1, 'řádků')
        return True
    except Exception as e:
        print('Starý feed nejde načíst:', e); return False

def tag(b, t):
    m = re.search(r'<%s>(.*?)</%s>' % (t, t), b, re.S)
    if not m: return ''
    v = m.group(1).strip()
    if v.startswith('<![CDATA['): v = v[9:-3]
    return html.unescape(v).strip()

def cisty_text(s):
    s = re.sub(r'<(style|script)[^>]*>.*?</\1>', ' ', s, flags=re.S | re.I)
    s = re.sub(r'<[^>]+>', ' ', s)
    s = html.unescape(s)
    s = re.sub(r'/\*.*?\*/', ' ', s, flags=re.S)                      # CSS komentáře
    s = re.sub(r'[^{}\n]{0,200}\{[^{}]*\}', ' ', s)                     # CSS pravidla  .x { ... }
    s = re.sub(r'\s+', ' ', s).strip()
    return s[:4900]

def bunka(v):
    return str(v).replace('\t', ' ').replace('\r', ' ').replace('\n', ' ')

def gtin_ok(g):
    if not re.fullmatch(r'\d{8}|\d{12}|\d{13}|\d{14}', g): return False
    d = [int(c) for c in g]; s = sum(x * (3 if i % 2 == 0 else 1) for i, x in enumerate(reversed(d[:-1])))
    return (10 - s % 10) % 10 == d[-1]

def prevod(xml):
    radky = []
    for m in re.finditer(r'<SHOPITEM>(.*?)</SHOPITEM>', xml, re.S):
        b = m.group(1)
        iid, url, img = tag(b, 'ITEM_ID'), tag(b, 'URL'), tag(b, 'IMGURL')
        cena = tag(b, 'PRICE_VAT')
        if not (iid and url and img and cena): continue
        try: cena = '%.2f CZK' % float(cena.replace(',', '.'))
        except ValueError: continue
        nazev = tag(b, 'PRODUCTNAME') or tag(b, 'PRODUCT')
        popis = cisty_text(tag(b, 'DESCRIPTION')) or nazev
        dd = tag(b, 'DELIVERY_DATE')
        try: dd = int(dd)
        except ValueError: dd = 0
        dostupnost = 'in_stock' if dd == 0 else ('backorder' if dd > 0 else 'out_of_stock')
        dalsi = [u.replace(',', '%2C') for u in re.findall(r'<IMGURL_ALTERNATIVE>(.*?)</IMGURL_ALTERNATIVE>', b, re.S)]
        params = {}
        for p in re.findall(r'<PARAM>(.*?)</PARAM>', b, re.S):
            n, v = tag(p, 'PARAM_NAME'), tag(p, 'VAL')
            if n and v: params[n] = v
        ean = tag(b, 'EAN')
        grp = tag(b, 'ITEMGROUP_ID')
        r = {'item_id': iid, 'title': nazev[:150], 'description': popis, 'url': url,
             'brand': tag(b, 'MANUFACTURER') or ZNACKA, 'seller_name': PRODEJCE, 'image_url': img,
             'additional_image_urls': ','.join(u.strip() for u in dalsi[:10]),
             'availability': dostupnost, 'price': cena, 'condition': 'new',
             'gtin': ean if gtin_ok(ean) else '', 'target_countries': '["CZ"]', 'store_country': 'CZ',
             'group_id': '', 'listing_has_variations': '', 'variant_dict': '', 'is_ads_eligible': 'true'}
        var = {k: params[k] for k in ('Velikost', 'Barva') if k in params}
        if grp and grp != iid and var:
            r.update(group_id=grp, listing_has_variations='true',
                     variant_dict=json.dumps(var, ensure_ascii=False, separators=(',', ':')))
        radky.append(r)
    return radky

def main():
    lokalni = sys.argv[1] if len(sys.argv) > 1 else None
    hodina = datetime.datetime.now(datetime.timezone.utc).hour
    if not lokalni and hodina % 6 != 0 and os.environ.get('VYNUTIT') != '1':
        if pouzij_stary('přepočet probíhá jen jednou za 6 hodin'): return
    try:
        xml = open(lokalni, encoding='utf-8').read() if lokalni else stahni(HEUREKA).decode('utf-8')
        if '</SHOP>' not in xml: raise ValueError('neúplný feed Heureky')
        radky = prevod(xml)
        if len(radky) < 500: raise ValueError('podezřele málo produktů (%d)' % len(radky))
    except Exception as e:
        print('VAROVÁNÍ:', e, flush=True)
        pouzij_stary('převod se nepovedl'); return
    os.makedirs('public', exist_ok=True)
    with open(CIL, 'w', encoding='utf-8', newline='') as f:
        f.write('\t'.join(SLOUPCE) + '\n')
        for r in radky: f.write('\t'.join(bunka(r[k]) for k in SLOUPCE) + '\n')
    print('openai-feed.tsv: %d položek' % len(radky))

main()
