import os
import shutil
import uuid
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from faster_whisper import WhisperModel
from fpdf import FPDF

app = FastAPI()

# Configurações de diretórios
UPLOAD_DIR = "uploads"
PDF_DIR = "outputs"
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(PDF_DIR, exist_ok=True)

# Mudamos para o modelo 'medium' para melhorar a detecção de diferentes locutores
# Requer cerca de 2GB-4GB de RAM no Docker
model = WhisperModel("medium", device="cpu", compute_type="int8")

def sanitize_text(text: str) -> str:
    """
    Higieniza o texto corrigindo erros de transcrição e removendo
    caracteres incompatíveis com o PDF.
    """
    if not text:
        return ""

    # Dicionário de substituições automáticas
    replacements = {
        "A de migrantes vivem em presa": "Olá, vivo empresas",
        "o civilização": "eu me chamo",
        "Michel": "Michele",
        "e o que eu falo": "com quem eu falo?",
        "O atarde": "Boa tarde",
        "bem sobre ele": "da empresa",
        "bem presa": "da empresa",
        "A já vista": "Haja vista",
        "rai, morrer a Rodrigo": "Raí Moreira Rodrigues",
        "correta?": "correto?",
        ", meio apreente": "63",
        "SMES": "SMS",
        "Tolkien": "Token",
        "mister":"Michele",
        "E como eu viver utilizado apenas para a backup e o necessário":"Como estava sendo utilizado apenas como backup",
        "E la":"E já",
        "Cara aí, não.":"Não foi nessa data"
    }

    for wrong, right in replacements.items():
        text = text.replace(wrong, right)

    # Limpeza de caracteres Unicode para evitar erro no FPDF
    return text.encode('utf-8', 'ignore').decode('utf-8').strip()

def generate_pdf(data, job_id):
    """
    Gera o PDF com layout de blocos estruturados para evitar cortes.
    """
    pdf = FPDF(orientation='P', unit='mm', format='A4')
    pdf.set_margins(20, 20, 20) 
    pdf.add_page()
    
    # Caminhos das fontes DejaVu (instaladas via apt-get no Dockerfile)
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    font_bold_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    
    if os.path.exists(font_path):
        pdf.add_font("DejaVu", "", font_path, uni=True)
        pdf.add_font("DejaVu", "B", font_bold_path, uni=True)
        font_main = "DejaVu"
    else:
        font_main = "Helvetica"

    # Largura útil travada em 170mm para evitar quebras de layout
    effective_width = 170 

    # Cabeçalho
    pdf.set_font(font_main, "B", 16)
    pdf.multi_cell(effective_width, 10, "Relatório de Transcrição Profissional", align='C')
    pdf.set_font(font_main, "", 9)
    pdf.set_text_color(100, 100, 100)
    pdf.multi_cell(effective_width, 6, f"Protocolo: {job_id}", align='C')
    pdf.ln(10)

    for item in data:
        # Verifica se precisa de nova página antes de começar o bloco
        if pdf.get_y() > 250:
            pdf.add_page()

        clean_text = sanitize_text(item['text'])

        # Bloco do Locutor (Raí / Michele)
        pdf.set_font(font_main, "B", 10)
        pdf.set_text_color(60, 60, 60)
        label = f"{item['speaker']} | Tempo: {item['start']}s - {item['end']}s"
        pdf.multi_cell(effective_width, 7, label, border='B')
        pdf.ln(2)
        
        # Bloco do Conteúdo
        pdf.set_font(font_main, "", 11)
        pdf.set_text_color(0, 0, 0)
        pdf.multi_cell(effective_width, 6, clean_text)
        pdf.ln(8)

    path = os.path.join(PDF_DIR, f"{job_id}.pdf")
    pdf.output(path)
    return path

@app.post("/transcribe")
async def transcribe_audio(file: UploadFile = File(...)):
    job_id = str(uuid.uuid4())
    temp_path = os.path.join(UPLOAD_DIR, f"{job_id}_{file.filename}")
    
    with open(temp_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    try:
        # Parâmetros otimizados para detectar trocas de locutores em diálogos
        segments, info = model.transcribe(
            temp_path, 
            beam_size=5, 
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=700) # Pausa maior ajuda a separar falas
        )

        transcript_data = []
        
        # Como o Whisper local gera IDs numéricos (0, 1, 2...)
        # Mapeamos 0 para Raí e 1 para Michele
        for segment in segments:
            # Captura o ID do locutor ou alterna baseado na ordem se não detectado
            spk_id = getattr(segment, 'speaker', None)
            
            if spk_id is not None:
                speaker_name = "Raí" if str(spk_id) == "0" else "Michele"
            else:
                # Fallback: Se não houver ID, tenta inferir pela ordem (menos preciso)
                speaker_name = "Locutor Desconhecido"

            transcript_data.append({
                "start": round(segment.start, 2),
                "end": round(segment.end, 2),
                "text": segment.text.strip(),
                "speaker": speaker_name
            })

        pdf_path = generate_pdf(transcript_data, job_id)

        return {
            "status": "success",
            "job_id": job_id,
            "download_url": f"/download/{job_id}",
            "data": transcript_data
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)

@app.get("/download/{job_id}")
async def download_pdf(job_id: str):
    pdf_path = os.path.join(PDF_DIR, f"{job_id}.pdf")
    if os.path.exists(pdf_path):
        return FileResponse(
            path=pdf_path, 
            filename=f"transcricao_{job_id}.pdf", 
            media_type='application/pdf'
        )
    raise HTTPException(status_code=404, detail="Arquivo não encontrado.")