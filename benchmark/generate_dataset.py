from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
import json
from decimal import Decimal
p=Path(__file__).resolve().parent; (p/'documents').mkdir(exist_ok=True); questions=[]; cases=[]
def pdf(name,pages):
 c=canvas.Canvas(str(p/'documents'/name),pagesize=A4,invariant=1)
 for title,lines in pages:
  c.setFillColor(HexColor('#173449')); c.rect(0,770,595,72,fill=1,stroke=0); c.setFillColor(HexColor('#ffffff')); c.setFont('Helvetica-Bold',21); c.drawString(42,798,title)
  c.setFillColor(HexColor('#182630')); y=735
  for line in lines:
   c.setFont('Helvetica',12); c.drawString(42,y,line); y-=27
  c.setFont('Helvetica',9); c.drawString(42,45,'SYNTHETIC TEST DOCUMENT - NOT FOR PAYMENT'); c.drawRightString(550,45,f'Page {c.getPageNumber()}'); c.showPage()
 c.save()
for i,(vendor,sku,item,days,iq,ip,extra) in enumerate([('Aster Office','AST-100','Office chairs',30,10,100,False),('Boreal Networks','BOR-200','Network switches',45,10,124,False),('Cobalt Tools','COB-300','Torque wrenches',60,12,100,False),('Delta Energy','DEL-400','Power meters',20,10,100,True),('Epsilon Lab','EPS-500','Safety sensors',15,10,100,False),('Fjord Systems','FJO-600','Cable assemblies',90,8,115,False)],1):
 prefix=f'case{i:02}'; po=f'{prefix}_order.pdf'; inv=f'{prefix}_invoice.pdf'; con=f'{prefix}_contract.pdf'; ref=f'PO-{202600+i}'; invref=f'INV-{202600+i}'; invoice_days=10 if i==5 else days
 common=[f'Supplier: {vendor}',f'Purchase order: {ref}','Buyer: Synthetic Procurement Lab','Currency: EUR']
 pdf(po,[('PURCHASE ORDER',common+[f'SKU: {sku}',f'Item: {item}','Quantity: 10','Unit price: EUR 100.00','Net total: EUR 1000.00'])])
 net=iq*ip+(50 if extra else 0)
 pdf(inv,[('INVOICE',common+[f'Invoice reference: {invref}',f'SKU: {sku}',f'Item: {item}',f'Quantity: {iq}',f'Unit price: EUR {ip:.2f}']+(['SKU: DEL-EXTRA','Item: Installation kit','Quantity: 1','Unit price: EUR 50.00'] if extra else [])+[f'Net total: EUR {net:.2f}',f'Payment due within {invoice_days} days.'])])
 pdf(con,[('SUPPLIER AGREEMENT',common+['Scope: supply of goods described in the purchase order.','Delivery: goods must be inspected on arrival.']),('PAYMENT CONDITIONS',[f'Supplier: {vendor}',f'Agreement reference: AGR-{202600+i}',f'Payment is due within {days} days of invoice receipt.','Payment method: bank transfer.','Disputes must be reported in writing.'])])
 findings=[]
 if iq!=10: findings.append({'sku':sku.lower(),'kind':'quantity_mismatch'})
 if ip!=100: findings.append({'sku':sku.lower(),'kind':'unit_price_mismatch'})
 if extra: findings.append({'sku':'del-extra','kind':'invoice_item_not_in_order'})
 cases.append(dict(case=prefix,invoice=inv,order=po,contract=con,expected_line_findings=findings,expected_payment_mismatch=invoice_days!=days,invoice_net=net,order_net=1000))
 def q(text,answer,evidence,category): questions.append(dict(id=f'q{len(questions)+1:03}',question=text,expected_answer=answer,evidence=[dict(filename=f,page_number=n) for f,n in evidence],category=category))
 q(f'Quel délai de paiement prévoit le contrat de {vendor} ?',str(days),[(con,2)],'cross_language')
 q(f'What is the net total on invoice {invref}?',str(net),[(inv,1)],'numeric')
 q(f'What is the ordered quantity of {sku} on purchase order {ref}?','10',[(po,1)],'exact_reference')
 q(f'Which payment method does the agreement with {vendor} specify?','bank transfer',[(con,2)],'semantic')
 q(f'Compare the invoice payment deadline and the agreement deadline for {vendor}.',f'{invoice_days} days; {days} days',[(inv,1),(con,2)],'multi_document')
for text in ['What is the CEO salary of Aster Office?','What is the IBAN of Boreal Networks?','Quel est le numéro de téléphone de Cobalt Tools ?','What is the insurance policy number of Delta Energy?','What is the VAT registration number of Epsilon Lab?','What is the delivery tracking number for Fjord Systems?']:
 q(text,None,[],'unanswerable')
(p/'questions.json').write_text(json.dumps(questions,indent=2,ensure_ascii=False)); (p/'cases.json').write_text(json.dumps(cases,indent=2))
