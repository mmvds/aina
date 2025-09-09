from typing import Optional
from PyPDF2 import PdfReader
from docx import Document
import io
from striprtf.striprtf import rtf_to_text


def parse_pdf_bytes(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    texts = []
    for page in reader.pages:
        txt = page.extract_text() or ""
        texts.append(txt)
    return "\n".join(texts)


def parse_docx_bytes(data: bytes) -> str:
    bio = io.BytesIO(data)
    doc = Document(bio)

    # Extract text from paragraphs
    text_parts = [p.text for p in doc.paragraphs if p.text.strip()]

    # Extract text from tables
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                cell_text = cell.text.strip()
                if cell_text:
                    text_parts.append(cell_text)

    return "\n".join(text_parts)


def parse_rtf_bytes(data: bytes) -> str:
    """Parse RTF file and extract text content."""
    try:
        # Try different encodings
        for encoding in ['cp1251', 'utf-8', 'utf-16', 'latin1']:
            try:
                rtf_content = data.decode(encoding, errors='ignore')
                if rtf_content.startswith('{') and '\\rtf' in rtf_content:
                    return rtf_to_text(rtf_content)
            except UnicodeDecodeError:
                continue

        # If RTF parsing fails, try simple text extraction
        rtf_text = data.decode('cp1251', errors='ignore')
        # Simple RTF text extraction - remove basic control sequences
        import re
        text = re.sub(r'\\[a-z]+\d*', '', rtf_text)
        text = re.sub(r'\{[^}]*\}', '', text)
        text = re.sub(r'\s+', ' ', text)
        return text.strip()
    except Exception as e:
        return f"Error parsing RTF file: {str(e)}"


def parse_vacancy_table_text(text: str) -> dict:
    """
    Parse vacancy text in table format and convert to structured JSON.

    Expected format:
    📄 Наименование поля
    🆔 ID: vac_xxx
    📝 Описание:
    Наименование поля    Значение
    Статус               Открыта
    Название             бизнес-аналитик
    ...
    """
    vacancy_data = {
        "источник": "",
        "статус": "Открыта",
        "название": "",
        "регион": "",
        "город": "",
        "адрес": "",
        "тип_трудового": "",
        "тип_занятости": "",
        "график_работы": "",
        "доход_руб_мес": None,
        "оклад_мин_руб_мес": None,
        "оклад_макс_руб_мес": None,
        "годовая_премия_%": None,
        "тип_премирования": "",
        "обязанности": "",
        "требования": "",
        "уровень_образования": "",
        "опыт_работы": "",
        "командировки": ""
    }

    lines = text.strip().split('\n')
    current_section = None
    multiline_text = []
    pending_field = None  # Track alternating field-value format

    for line in lines:
        line = line.strip()
        if not line:
            continue

        # Skip header lines
        if line.startswith('📄') or line.startswith('🆔') or line.startswith('📝'):
            continue

        # Check if this is a field-value pair (contains tab or multiple spaces)
        if '\t' in line or '  ' in line:
            # Split by tab or multiple spaces
            parts = line.split('\t') if '\t' in line else line.split('  ')
            parts = [p.strip() for p in parts if p.strip()]

            if len(parts) >= 2:
                field = parts[0].lower().replace(' ', '_').replace('(', '').replace(')', '').replace('/', '_')
                value = ' '.join(parts[1:])

                # Skip table headers
                if field in ['наименование_поля', 'значение']:
                    continue

                # Map fields to our structure
                field_mapping = {
                    'статус': 'статус',
                    'название': 'название',
                    'регион': 'регион',
                    'город': 'город',
                    'адрес': 'адрес',
                    'тип_трудового': 'тип_трудового',
                    'тип_занятости': 'тип_занятости',
                    'текст_график_работы': 'график_работы',
                    'график_работы': 'график_работы',
                    'доход_руб_мес': 'доход_руб_мес',
                    'оклад_макс._руб_мес': 'оклад_макс_руб_мес',
                    'оклад_мин._руб_мес': 'оклад_мин_руб_мес',
                    'годовая_премия_%': 'годовая_премия_%',
                    'тип_премирования._описание': 'тип_премирования',
                    'тип_премирования': 'тип_премирования',
                    'обязанности_для_публикации': 'обязанности',
                    'обязанности': 'обязанности',
                    'требования': 'требования'
                }

                mapped_field = field_mapping.get(field, field)
                if mapped_field in vacancy_data:
                    # Handle numeric fields
                    if mapped_field in ['доход_руб_мес', 'оклад_мин_руб_мес', 'оклад_макс_руб_мес', 'годовая_премия_%']:
                        try:
                            vacancy_data[mapped_field] = float(value) if value else None
                        except ValueError:
                            vacancy_data[mapped_field] = None
                    else:
                        vacancy_data[mapped_field] = value

        # Handle alternating field-value format (each field on separate line)
        else:
            # Skip table headers
            if line.lower() in ['наименование поля', 'значение']:
                continue

            if not pending_field:
                # This is likely a field name
                pending_field = line.strip()
            else:
                # This is likely a value for the previous field
                field = pending_field.lower().replace(' ', '_').replace('(', '').replace(')', '').replace('/', '_').replace('.', '')

                # Map fields to our structure
                field_mapping = {
                    'статус': 'статус',
                    'название': 'название',
                    'регион': 'регион',
                    'город': 'город',
                    'адрес': 'адрес',
                    'тип_трудового': 'тип_трудового',
                    'тип_занятости': 'тип_занятости',
                    'текст_график_работы': 'график_работы',
                    'график_работы': 'график_работы',
                    'доход_руб_мес': 'доход_руб_мес',
                    'оклад_макс_руб_мес': 'оклад_макс_руб_мес',
                    'оклад_мин_руб_мес': 'оклад_мин_руб_мес',
                    'годовая_премия_%': 'годовая_премия_%',
                    'тип_премирования_описание': 'тип_премирования',
                    'тип_премирования': 'тип_премирования',
                    'обязанности_для_публикации': 'обязанности',
                    'обязанности': 'обязанности',
                    'требования_для_публикации': 'требования',
                    'требования': 'требования'
                }

                mapped_field = field_mapping.get(field, field)
                if mapped_field in vacancy_data:
                    # Handle numeric fields
                    if mapped_field in ['доход_руб_мес', 'оклад_мин_руб_мес', 'оклад_макс_руб_мес', 'годовая_премия_%']:
                        try:
                            vacancy_data[mapped_field] = float(line.strip()) if line.strip() else None
                        except ValueError:
                            vacancy_data[mapped_field] = None
                    else:
                        vacancy_data[mapped_field] = line.strip()

                # Reset pending field
                pending_field = None

    # Handle multiline sections (separate loop to avoid indentation issues)
    for line in lines:
        line = line.strip()
        if not line:
            continue

        if current_section:
            if line.startswith('-') or len(line) > 50:  # Likely continuation of duties/requirements
                multiline_text.append(line)
            else:
                # End of multiline section
                if multiline_text:
                    vacancy_data[current_section] = '\n'.join(multiline_text).strip()
                    multiline_text = []
                    current_section = None

                # Check if this is a new section
                if 'обязанности' in line.lower():
                    current_section = 'обязанности'
                    multiline_text = []
                elif 'требования' in line.lower():
                    current_section = 'требования'
                    multiline_text = []

    # Save any remaining multiline text
    if multiline_text and current_section:
        vacancy_data[current_section] = '\n'.join(multiline_text).strip()

    return vacancy_data
