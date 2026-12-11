"""Generate a separate, unseen-by-the-original-benchmark synthetic challenge corpus.
Run with reportlab installed. No ground truth is sent to the model.
"""
import json
import io
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from reportlab.lib.utils import ImageReader
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4

ROOT=Path(__file__).parent/'challenge'
(ROOT/'documents').mkdir(parents=True,exist_ok=True)
questions=[]; cases=[]

def scanned_pdf(name, title, lines):
    # Raster-only page, modest skew and JPEG artifacts. Not a real-world scan.
    image=Image.new('RGB',(1190,1684),'#f8f7f2')
    draw=ImageDraw.Draw(image)
    title_font=ImageFont.load_default(size=38)
    font=ImageFont.load_default(size=24)
    draw.text((78,75),title,font=title_font,fill='#273744')
    draw.line((78,139,1100,139),fill='#667782',width=2)
    y=182
    for line in lines:
        draw.text((80,y),line,font=font,fill='#34404a'); y+=43
    draw.text((78,1590),'FICTIONAL BENCHMARK - NOT FOR PAYMENT',font=font,fill='#65737b')
    image=image.rotate(.65,resample=Image.Resampling.BICUBIC,fillcolor='#f8f7f2').filter(ImageFilter.GaussianBlur(.35))
    stream=io.BytesIO(); image.save(stream,format='JPEG',quality=72);stream.seek(0)
    c=canvas.Canvas(str(ROOT/'documents'/name),pagesize=A4,invariant=1)
    c.drawImage(ImageReader(stream),0,0,width=A4[0],height=A4[1]);c.showPage();c.save()


def pdf(name,title,lines,style,second=None):
    c=canvas.Canvas(str(ROOT/'documents'/name),pagesize=A4,invariant=1)
    for heading,body in [(title,lines)]+([('COMMERCIAL CONDITIONS',second)] if second else []):
        c.setFillColor(HexColor('#23384b')); c.setFont('Helvetica-Bold',18); c.drawString(40,790,heading)
        c.setStrokeColor(HexColor('#718b9c')); c.line(40,777,550,777)
        y=748
        for i,line in enumerate(body):
            c.setFont('Helvetica-Bold' if i==0 else 'Helvetica',11 if style==0 else 10)
            if style==1 and i%2==0: c.setFillColor(HexColor('#e8edf0')); c.rect(37,y-6,520,20,fill=1,stroke=0)
            c.setFillColor(HexColor('#23384b')); c.drawString(40,y,line); y-=23 if style==0 else 19
        c.setFont('Helvetica',9); c.drawString(40,40,'FICTIONAL BENCHMARK - NOT FOR PAYMENT'); c.showPage()
    c.save()

for i,(supplier,qty,price,days,invoice_days,missing) in enumerate([
 ('Northstar Components',5,80,30,30,False),('Northstar Component Services',7,80,45,45,False),
 ('Harbor Instruments',5,85,30,15,False),('Harbor Industrial',5,80,60,60,True)],1):
    po=f'PO-X{800+i}'; inv=f'INV-X{800+i}'; agr=f'AGR-X{800+i}'; sku=f'NX-{800+i}'; other=f'AX-{800+i}'
    names={k:f'challenge{i:02}_{k}.pdf' for k in ('invoice','order','contract')}
    common=[f'Purchase order: {po}',f'Supplier: {supplier}','Currency: EUR','Customer: Demo Manufacturing']
    def item(code,desc,q,p):return [f'SKU: {code}',f'Item: {desc}',f'Quantity: {q}',f'Unit price: EUR {p:.2f}']
    order=common+item(sku,'Sensor bracket',5,80)+item(other,'Mounting plate',2,45)+['Net total: EUR 490.00']
    total=qty*price+(0 if missing else 90)
    invoice=common+[f'Invoice reference: {inv}']+item(sku,'Sensor bracket',qty,price)+(item(other,'Mounting plate',2,45) if not missing else [])+[f'Net total: EUR {total:.2f}',f'Payment due within {invoice_days} days of invoice receipt.']
    pdf(names['order'],'PURCHASE ORDER',order,i%2)
    if i==4: scanned_pdf(names['invoice'],'INVOICE',invoice)
    else: pdf(names['invoice'],'INVOICE',invoice,(i+1)%2)
    pdf(names['contract'],'SUPPLIER AGREEMENT',common+['Delivery subject to inspection.','Earlier offer: payment within 10 days (superseded).','Prior offers do not override the signed terms.'],i%2,[f'Supplier: {supplier}',f'Agreement reference: {agr}',f'Payment is due within {days} days of invoice receipt.','Payment method: bank transfer.','Disputes must be submitted in writing.'])
    findings=[]
    if qty!=5: findings.append({'kind':'quantity_mismatch','sku':sku.lower()})
    if price!=80: findings.append({'kind':'unit_price_mismatch','sku':sku.lower()})
    if missing: findings.append({'kind':'order_item_not_in_invoice','sku':other.lower()})
    def gold_item(code,desc,q,p):return dict(sku=code,description=desc,quantity=str(q),unit_price=str(p))
    common_gold=dict(supplier=supplier,order_reference=po,currency='EUR')
    gold={
        'invoice':dict(**common_gold,kind='invoice',invoice_reference=inv,agreement_reference=None,net_total=str(total),payment_days=str(invoice_days),payment_basis='invoice receipt',payment_method=None,items=[gold_item(sku,'Sensor bracket',qty,price)]+([] if missing else [gold_item(other,'Mounting plate',2,45)])),
        'order':dict(**common_gold,kind='purchase_order',invoice_reference=None,agreement_reference=None,net_total='490',payment_days=None,payment_basis=None,payment_method=None,items=[gold_item(sku,'Sensor bracket',5,80),gold_item(other,'Mounting plate',2,45)]),
        'contract':dict(**common_gold,kind='supplier_agreement',invoice_reference=None,agreement_reference=agr,net_total=None,payment_days=str(days),payment_basis='invoice receipt',payment_method='bank transfer',items=[]),
    }
    values=[]
    if qty!=5: values.append(dict(kind='quantity_mismatch',sku=sku.lower(),actual=str(qty),expected='5'))
    if price!=80: values.append(dict(kind='unit_price_mismatch',sku=sku.lower(),actual=str(price),expected='80'))
    if missing: values.append(dict(kind='order_item_not_in_invoice',sku=other.lower(),actual=None,expected=other.lower()))
    if days!=invoice_days: values.append(dict(kind='payment_duration_mismatch',sku=None,actual=str(invoice_days),expected=str(days)))
    cases.append(dict(case=f'challenge{i:02}',**names,expected_line_findings=findings,expected_payment_mismatch=days!=invoice_days,invoice_net=total,order_net=490,expected_extractions=gold,expected_finding_values=values))
    for text,answer,ev,cat in [(f'Quel délai de paiement prévoit le contrat de {supplier} ?',str(days),[('contract',2)],'cross_language'),(f'What is the net total of {inv}?',str(total),[('invoice',1)],'numeric'),(f'What quantity of {sku} was ordered on {po}?','5',[('order',1)],'exact_reference'),(f'Compare invoice and agreement payment durations for {supplier}.',f'{invoice_days} days; {days} days',[('invoice',1),('contract',2)],'multi_document'),(f'What is the bank account number for {supplier}?',None,[],'unanswerable')]:
        questions.append(dict(id=f'x{len(questions)+1:03}',question=text,expected_answer=answer,evidence=[dict(filename=names[k],page_number=n) for k,n in ev],category=cat))
(ROOT/'questions.json').write_text(json.dumps(questions,indent=2,ensure_ascii=False));(ROOT/'cases.json').write_text(json.dumps(cases,indent=2))
