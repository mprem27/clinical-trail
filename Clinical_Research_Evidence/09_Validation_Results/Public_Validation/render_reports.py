"""Produce the research and reviewer-response PDFs from the audit text."""

from html import escape
from pathlib import Path
import re

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table

ROOT = Path(__file__).resolve().parent
PAPER = ROOT.parents[2] / 'ICAAIC_198_V5.3.1_Public_Validation_LaTeX'
OUTPUT = ROOT / 'deliverables'
STYLES = getSampleStyleSheet()
STYLES.add(ParagraphStyle('Cell', parent=STYLES['BodyText'], fontSize=8, leading=10, alignment=TA_LEFT))
STYLES['BodyText'].spaceAfter = 7
STYLES['Heading2'].spaceBefore = 10
STYLES['Title'].alignment = TA_LEFT
STYLES['Title'].spaceAfter = 12


def formatted(text):
    text = text.replace('ρ', 'rho').replace('κ', 'kappa')
    links = re.compile(r'\[([^\]]+)\]\((https?://[^)]+)\)')
    markup = []
    position = 0
    for link in links.finditer(text):
        markup.append(escape(text[position:link.start()]))
        markup.append(f'<link color="#245c80" href="{escape(link[2], quote=True)}">{escape(link[1])}</link>')
        position = link.end()
    markup.append(escape(text[position:]))
    return re.sub(r'\*\*([^*]+)\*\*', r'<b>\1</b>', ''.join(markup))


def footer(canvas, document):
    canvas.setFont('Helvetica', 8)
    canvas.setFillColor(colors.HexColor('#526477'))
    canvas.drawString(40, 26, 'Clinical Trial Intelligence v5.3.1')
    canvas.drawRightString(A4[0]-40, 26, str(document.page))


def render(out, content):
    doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=40, rightMargin=40, topMargin=39, bottomMargin=43)
    blocks = []
    table_data = []
    for line in content.splitlines() + ['']:
        if line.startswith('|'):
            values = [entry.strip() for entry in line.strip('|').split('|')]
            if not all(re.fullmatch(r'[: -]+', entry) for entry in values):
                table_data.append([Paragraph(formatted(entry), STYLES['Cell']) for entry in values])
            continue
        if table_data:
            table = Table(table_data, colWidths=[(A4[0]-80)/len(table_data[0])]*len(table_data[0]), repeatRows=1)
            table.setStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e5eef4')),
                      ('VALIGN',(0,0),(-1,-1),'TOP'),
                      ('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f3f6f7')]),
                      ('BOTTOMPADDING',(0,0),(-1,-1),6),('TOPPADDING',(0,0),(-1,-1),6)])
            blocks.extend([table, Spacer(1,9)])
            table_data = []
        if line.startswith('# '):
            blocks.append(Paragraph(formatted(line[2:]),STYLES['Title']))
        elif line.startswith('## '):
            blocks.append(Paragraph(formatted(line[3:]),STYLES['Heading2']))
        elif line.strip():
            blocks.append(Paragraph(formatted(line),STYLES['BodyText']))
    doc.build(blocks,onFirstPage=footer,onLaterPages=footer)


def main():
    scientific = (ROOT/'Scientific_Validation_Report.md').read_text(encoding='utf-8')
    intro, risk = scientific.split('## Prolonged-duration alerts',1)
    risk, pci = risk.split('## Independent protocol complexity comparison',1)
    pci, provenance = pci.split('## Reproduction and data limits',1)
    render(OUTPUT/'Scientific_Validation_Report.pdf',scientific)
    render(OUTPUT/'Model_Validation_Report.pdf','# Prolonged-duration model validation\n\n'+risk)
    render(OUTPUT/'PCI_External_Validation_Report.pdf','# External PCI validation\n\n'+pci)
    response = (ROOT/'IEEE_Reviewer_Requirement_Coverage.md').read_text(encoding='utf-8')
    mapping = (ROOT/'IEEE_Reviewer_Comment_Mapping.md').read_text(encoding='utf-8')
    render(PAPER/'IEEE_Reviewer_Response.pdf',response+'\n'+mapping.replace('# Manuscript','## Manuscript',1))


if __name__ == '__main__':
    main()
