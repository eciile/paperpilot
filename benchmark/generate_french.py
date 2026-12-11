"""Generate fictional French procurement documents and paired EN/FR questions.

The annotations and fixtures are ground truth, never live model predictions.
Regenerate only intentionally: PDF bytes may vary with dependency versions.
"""
from decimal import Decimal
from pathlib import Path
import io
import json
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import reportlab
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'french'
FOOTER = 'DOCUMENT FICTIF - NE PAS PAYER'


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def amount(value):
    return format(Decimal(str(value)), ',.2f').replace(',', ' ').replace('.', ',')


def quantity(value):
    return format(Decimal(str(value)), 'f').replace('.', ',')


def pdf(name, pages, variant=0, scanned=False):
    c = canvas.Canvas(str(OUT / 'documents' / name), pagesize=A4, invariant=1)
    for number, (title, lines) in enumerate(pages, 1):
        if scanned:
            # Raster-only page, with light skew and blur rather than a text layer.
            im = Image.new('RGB', (1488, 2105), '#f9f8f3')
            d = ImageDraw.Draw(im)
            # PIL's default embedded font does not cover all French glyphs.
            fonts = Path(reportlab.__file__).parent / 'fonts'
            title_font = ImageFont.truetype(str(fonts / 'VeraBd.ttf'), size=48)
            body_font = ImageFont.truetype(str(fonts / 'Vera.ttf'), size=31)
            d.text((92, 75), title, font=title_font, fill='#253a44')
            d.line((90, 150, 1398, 150), fill='#61747b', width=3)
            y = 206
            for line in lines:
                assert d.textlength(line, font=body_font) < 1300, line
                d.text((92, y), line, font=body_font, fill='#283842')
                y += 59
            assert y < 1930
            d.text((92, 1990), f'{FOOTER} / Page {number}', font=body_font, fill='#61747b')
            im = im.rotate(.6, resample=Image.Resampling.BICUBIC, fillcolor='#f9f8f3').filter(ImageFilter.GaussianBlur(.35))
            buffer = io.BytesIO(); im.save(buffer, 'JPEG', quality=76); buffer.seek(0)
            c.drawImage(ImageReader(buffer), 0, 0, width=A4[0], height=A4[1])
        else:
            c.setFillColor(HexColor('#23384b')); c.setFont('Helvetica-Bold', 19)
            c.drawString(40, 788, title)
            c.setStrokeColor(HexColor('#728696')); c.line(40, 772, 555, 772)
            y = 740
            for j, line in enumerate(lines):
                if variant == 1 and j % 2 == 0:
                    c.setFillColor(HexColor('#edf1f3')); c.rect(37, y - 6, 520, 20, fill=1, stroke=0)
                c.setFillColor(HexColor('#23384b')); c.setFont('Helvetica', 12 if variant == 0 else 11)
                assert c.stringWidth(line, 'Helvetica', 12 if variant == 0 else 11) < 515, line
                c.drawString(40, y, line)
                y -= 28 if variant == 0 else 24
            assert y > 65
            c.setFont('Helvetica', 9); c.drawString(40, 38, f'{FOOTER} / Page {number}')
        c.showPage()
    c.save()


def fact(value, quote, page=1):
    return {'value': value, 'quote': quote, 'page': page}



def build_paired_questions(cases, document_language, prefix):
    """Use identical intents and evidence for English and French questions."""
    out = []
    for case in cases:
        gold = case['expected_extractions']
        invoice, order, contract = (gold[k] for k in ('invoice', 'order', 'contract'))
        supplier = invoice['supplier']; inv = invoice['invoice_reference']
        po = order['order_reference']; sku = order['items'][0]['sku']; qty = order['items'][0]['quantity']
        a, b = invoice['payment_days'], contract['payment_days']
        intents = [
            ('contract_duration', f'Quel délai de paiement prévoit le contrat de {supplier} ?',
             f'What payment duration is specified in the supplier agreement for {supplier}?', b, b, [('contract', 2)]),
            ('invoice_total', f'Quel est le total hors taxes de la facture {inv} ?',
             f'What is the net total of invoice {inv}, excluding tax?', invoice['net_total'], invoice['net_total'], [('invoice', 1)]),
            ('ordered_quantity', f'Quelle quantité de {sku} a été commandée sur le bon de commande {po} ?',
             f'What quantity of {sku} was ordered on purchase order {po}?', qty, qty, [('order', 1)]),
            ('compare_duration', f'Compare les délais de paiement indiqués sur la facture et le contrat de {supplier}.',
             f'Compare the stated payment durations on the invoice and supplier agreement for {supplier}.',
             f'Facture : {a} jours ; contrat : {b} jours', f'Invoice: {a} days; agreement: {b} days', [('invoice', 1), ('contract', 2)]),
            ('unanswerable', f'Quel est le numéro de compte bancaire de {supplier} ?',
             f'What is the bank account number for {supplier}?', None, None, []),
        ]
        for intent, fr, en, answer_fr, answer_en, evidence in intents:
            pair = f'{case["case"]}-{intent}'
            for lang, question, answer in [('fr', fr, answer_fr), ('en', en, answer_en)]:
                out.append(dict(id=f'{prefix}{len(out)+1:03}', pair_id=pair,
                    document_language=document_language, question_language=lang,
                    question=question, expected_answer=answer, category=intent,
                    evidence=[dict(filename=case[k], page_number=p) for k, p in evidence]))
    return out


def generate():
    (OUT / 'documents').mkdir(parents=True, exist_ok=True)
    # Supplier, ordered quantity, ordered unit price, invoiced quantity,
    # invoiced unit price, contract days, invoice days, missing second item.
    configs = [
        ('Atelier de la Loire', '2', '1250.50', '2', '1250.50', 30, 30, False),
        ('Ateliers de Loire Services', '4', '128.40', '5', '128.40', 45, 45, False),
        ('Équipements Rhône', '3', '980.25', '3', '995.75', 45, 30, False),
        ('Équipements Rhône Services', '6', '210.35', '6', '210.35', 60, 60, True),
    ]
    cases = []; references = {}; fixtures = {}
    for i, (supplier, oq, op, iq, ip, days, invoice_days, missing) in enumerate(configs, 1):
        po = f'BC-F{900+i}'; inv = f'FAC-F{900+i}'; agr = f'CTR-F{900+i}'
        sku = f'RF-{900+i}'; other = f'AC-{900+i}'
        names = {k: f'fr{i:02}_{k}.pdf' for k in ('invoice', 'order', 'contract')}
        second_qty = '2.5' if i == 3 else '4'
        second_price = '12.25' if i == 1 else '75.50' if i == 2 else '14.40' if i == 3 else '45.80'
        desc = ['Pompe hydraulique', 'Capteur de pression', 'Moteur électrique', 'Boîtier étanche'][i-1]
        other_desc = ['Joint renforcé', 'Câble blindé', 'Profilé aluminium', 'Kit de fixation'][i-1]
        invoice_label = ['Référence facture', 'N° de facture', 'Référence de la facture', 'Facture n°'][i-1]
        agreement_label = ['Référence du contrat', 'Réf. contrat', 'N° du contrat', 'Contrat n°'][i-1]
        currency_source = '€' if i == 4 else 'EUR'
        currency_line = f'Devise : {currency_source}'
        common = [f'Fournisseur : {supplier}', f'Bon de commande : {po}', currency_line, 'Client : Laboratoire fictif des achats']
        basis = 'réception de la facture'
        def pay(n, explicit=True):
            return f'Paiement à {n} jours à compter de la réception de la facture.' if explicit else f'Paiement à {n} jours.'
        def item(code, description, q, p):
            lines = [f'Référence article : {code}', f'Désignation : {description}', f'Quantité : {quantity(q)}',
                     f'Prix unitaire HT : {amount(p)} {currency_source}']
            value = {'sku': fact(code, lines[0]), 'description': fact(description, lines[1]),
                     'quantity': fact(quantity(q), lines[2]), 'unit_price': fact(f'{amount(p)} {currency_source}', lines[3]),
                     'evidence': {'page': 1, 'quote': '\n'.join(lines)}}
            gold = dict(sku=code, description=description, quantity=str(Decimal(q)), unit_price=str(Decimal(p)))
            return lines, value, gold
        second = item(other, other_desc, second_qty, second_price)
        ord_item = item(sku, desc, oq, op); inv_item = item(sku, desc, iq, ip)
        order_items = [ord_item, second]; invoice_items = [inv_item] + ([] if missing else [second])
        def total(items):
            return sum((Decimal(x[2]['quantity']) * Decimal(x[2]['unit_price']) for x in items), Decimal(0))
        order_total, invoice_total = total(order_items), total(invoice_items)
        gold_common = dict(supplier=supplier, order_reference=po, currency='EUR')
        raw_common = dict(supplier=fact(supplier, common[0]), order_reference=fact(po, common[1]), currency=fact(currency_source, currency_line),
                          kind_evidence=None, invoice_reference=None, agreement_reference=None, net_total=None,
                          payment_days=None, payment_basis=None, payment_method=None, items=[])
        gold = {}; raw = {}; page_sets = {}
        for key, items, subtotal in [('order', order_items, order_total), ('invoice', invoice_items, invoice_total)]:
            invoice = key == 'invoice'; heading = 'FACTURE' if invoice else 'BON DE COMMANDE'; kind = 'invoice' if invoice else 'purchase_order'
            inv_line = f'{invoice_label} : {inv}'
            total_line = f'Total HT : {amount(subtotal)} {currency_source}'
            payment = pay(invoice_days, explicit=not missing)
            body = common + ([inv_line] if invoice else []) + [line for it in items for line in it[0]] + [total_line] + ([payment] if invoice else [])
            page_sets[key] = [(heading, body)]
            raw[key] = dict(raw_common, kind=kind, invoice_reference=fact(inv, inv_line) if invoice else None,
                net_total=fact(f'{amount(subtotal)} {currency_source}', total_line), payment_days=fact(str(invoice_days), payment) if invoice else None,
                payment_basis=fact(basis, payment) if invoice and not missing else None, items=[it[1] for it in items])
            gold[key] = dict(gold_common, kind=kind, invoice_reference=inv if invoice else None, agreement_reference=None,
                net_total=str(subtotal), payment_days=str(invoice_days) if invoice else None,
                payment_basis=basis if invoice and not missing else None, payment_method=None, items=[it[2] for it in items])
        agr_line = f'{agreement_label} : {agr}'; payment = pay(days)
        method = 'virement bancaire'; method_line = f'Mode de règlement : {method}.'
        page_sets['contract'] = [('CONTRAT FOURNISSEUR' if i != 3 else 'CONTRAT DE FOURNITURE', common + [
            'Objet : fourniture des articles du bon de commande.', 'Contrôle des marchandises à la livraison.',
            'Ancienne offre : règlement à 10 jours (annulée).', 'Seules les conditions signées en page 2 sont applicables.']),
            ('CONDITIONS DE RÈGLEMENT', [common[0], agr_line, payment, method_line, 'Toute contestation doit être formulée par écrit.'])]
        raw['contract'] = dict(raw_common, kind='supplier_agreement', agreement_reference=fact(agr, agr_line, 2),
            # Deliberately simulate the known duplicate-reference model error.
            invoice_reference=fact(agr, agr_line, 2), payment_days=fact(str(days), payment, 2),
            payment_basis=fact(basis, payment, 2), payment_method=fact(method, method_line, 2))
        gold['contract'] = dict(gold_common, kind='supplier_agreement', invoice_reference=None, agreement_reference=agr,
            net_total=None, payment_days=str(days), payment_basis=basis, payment_method=method, items=[])
        for key in ('invoice', 'order', 'contract'):
            pages = page_sets[key]; filename = names[key]
            pdf(filename, pages, variant=(i + (key == 'invoice')) % 2, scanned=i == 4 and key == 'invoice')
            references[filename] = {str(n): '\n'.join([title, *body, f'{FOOTER} / Page {n}']) for n, (title, body) in enumerate(pages, 1)}
            fixtures[filename] = raw[key]
        values = []
        if Decimal(iq) != Decimal(oq): values.append(dict(kind='quantity_mismatch', sku=sku.lower(), actual=iq, expected=oq))
        if Decimal(ip) != Decimal(op): values.append(dict(kind='unit_price_mismatch', sku=sku.lower(), actual=ip, expected=op))
        if missing: values.append(dict(kind='order_item_not_in_invoice', sku=other.lower(), actual=None, expected=other.lower()))
        if days != invoice_days: values.append(dict(kind='payment_duration_mismatch', sku=None, actual=str(invoice_days), expected=str(days)))
        cases.append(dict(case=f'fr{i:02}', **names,
            expected_line_findings=[dict(kind=x['kind'], sku=x['sku']) for x in values if x['kind'] != 'payment_duration_mismatch'],
            expected_payment_mismatch=days != invoice_days, invoice_net=str(invoice_total), order_net=str(order_total),
            expected_extractions=gold, expected_finding_values=values))
    write_json(OUT / 'cases.json', cases)
    write_json(OUT / 'ocr_reference.json', references)
    write_json(OUT / 'gold_extraction_fixtures.json', fixtures)
    write_json(OUT / 'questions.json', build_paired_questions(cases, 'fr', 'fr'))
    english = json.loads((ROOT / 'challenge' / 'cases.json').read_text(encoding='utf-8'))
    write_json(ROOT / 'challenge' / 'questions_bilingual.json', build_paired_questions(english, 'en', 'en'))


if __name__ == '__main__':
    generate()
