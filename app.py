import streamlit as st
import requests
from bs4 import BeautifulSoup
from llama_cpp import Llama
import pdfplumber
from docx import Document
from fpdf import FPDF
import io

@st.cache_resource
def load_model():
    return Llama(model_path="Vietsumma_1kstep_Qwen2.5-7B.Q4_K_M.gguf", n_ctx=8192)

llm = load_model()

# các gàm trích xuất, tạo file
def get_web_content(url):
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        response = requests.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(response.content, 'html.parser')
        paragraphs = soup.find_all('p')
        valid_paragraphs = [p.get_text().strip() for p in paragraphs if len(p.get_text().strip()) > 50]
        return "\n\n".join(valid_paragraphs[:25])
    except Exception as e:
        return f"Lỗi cào web: {e}"

def get_pdf_text(uploaded_file):
    try:
        with pdfplumber.open(uploaded_file) as pdf:
            return "\n".join([page.extract_text() for page in pdf.pages]).strip()
    except Exception as e:
        return f"Lỗi đọc file PDF: {e}"

def get_docx_text(uploaded_file):
    try:
        doc = Document(uploaded_file)
        return "\n".join([para.text for para in doc.paragraphs]).strip()
    except Exception as e:
        return f"Lỗi đọc file Word: {e}"

def create_docx(text):
    doc = Document()
    doc.add_paragraph(text)
    bio = io.BytesIO()
    doc.save(bio)
    return bio.getvalue()

def create_pdf(text):
    pdf = FPDF()
    pdf.add_page()
    try:
        pdf.add_font("ArialVN", "", "arial.ttf")
        pdf.set_font("ArialVN", size=12)
    except RuntimeError:
        pdf.set_font("Helvetica", size=12)
        text = text.encode('latin-1', 'replace').decode('latin-1')
    pdf.multi_cell(0, 10, txt=text)
    return bytes(pdf.output())

# Thiết lập bộ nhớ
if "chats" not in st.session_state:
    st.session_state.chats = {"Hội thoại 1": []}
if "current_chat" not in st.session_state:
    st.session_state.current_chat = "Hội thoại 1"
if "chat_counter" not in st.session_state:
    st.session_state.chat_counter = 1
if "is_processing" not in st.session_state:
    st.session_state.is_processing = False
if "pending_task" not in st.session_state:
    st.session_state.pending_task = None
    
# Quản lý văn bản gốc của từng hội thoại
if "doc_contexts" not in st.session_state:
    st.session_state.doc_contexts = {"Hội thoại 1": ""}

# seide bar
with st.sidebar:
    st.title("🗂️ Lịch sử hội thoại")
    
    # Khóa nút nếu đang xử lý
    if st.button("➕ Tạo hội thoại mới", use_container_width=True, type="primary", disabled=st.session_state.is_processing):
        st.session_state.chat_counter += 1
        name = f"Hội thoại {st.session_state.chat_counter}"
        st.session_state.chats[name] = []
        st.session_state.doc_contexts[name] = "" # reset bộ nhớ ngầm
        st.session_state.current_chat = name
        st.rerun()
    
    st.divider()
    chat_names = list(st.session_state.chats.keys())
    current_index = chat_names.index(st.session_state.current_chat)
    
    # Khóa nút chuyển đổi lịch sử nếu đang xử lý
    selected_chat = st.radio("Lịch sử:", chat_names, index=current_index, disabled=st.session_state.is_processing)
    if selected_chat != st.session_state.current_chat:
        st.session_state.current_chat = selected_chat
        st.rerun()

# Giao diện chính
st.title(f"🤖 ChatBot Tóm Tắt Văn Bản - {st.session_state.current_chat}")

# Khóa nút tải file nếu đang xử lý
uploaded_file = st.file_uploader(
    "Gửi file Word/PDF", 
    type=["pdf", "docx"], 
    disabled=st.session_state.is_processing,
    key=f"uploader_{st.session_state.current_chat}"
)
current_messages = st.session_state.chats[st.session_state.current_chat]

# Hiển thị lịch sử chat
for idx, message in enumerate(current_messages):
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        
        # Thêm các nút Copy/Download nếu là Bot trả lời (và không phải thông báo lỗi)
        if message["role"] == "assistant" and not message["content"].startswith("❌ "):
            col1, col2, col3 = st.columns([1, 1, 1])
            summary_text = message["content"]
            
            with col1:
                if st.button(f"📋 Copy Text", key=f"cp_{idx}", disabled=st.session_state.is_processing):
                    st.code(summary_text, language=None)
            
            with col2:
                st.download_button(
                    label="📄 Tải Word",
                    data=create_docx(summary_text),
                    file_name=f"tom_tat_{idx}.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    key=f"word_{idx}",
                    disabled=st.session_state.is_processing
                )
            
            with col3:
                st.download_button(
                    label="📕 Tải PDF",
                    data=create_pdf(summary_text),
                    file_name=f"tom_tat_{idx}.pdf",
                    mime="application/pdf",
                    key=f"pdf_{idx}",
                    disabled=st.session_state.is_processing
                )

# -Logic xử lí tóm tắt và chat
def process_summary(input_text, is_file=False):
    content = input_text
    final_prompt = ""
    raw_text_to_remember = ""

    # ceck và format input đúng điều kiện
    if is_file:
        raw_text_to_remember = content
        final_prompt = f"Tóm tắt ngắn gọn nội dung sau:\n\n{content}"
        # Lưu thẳng văn bản gốc vào bộ nhớ ngầm của hội thoại hiện tại
        st.session_state.doc_contexts[st.session_state.current_chat] = raw_text_to_remember
        
    elif isinstance(content, str) and content.startswith(("http://", "https://")):
        web_text = get_web_content(content)
        if "Lỗi cào web:" in web_text:
            current_messages.append({"role": "assistant", "content": f"❌ {web_text}"})
            return
        raw_text_to_remember = web_text
        final_prompt = f"Tóm tắt ngắn gọn nội dung sau:\n\n{web_text}"
        # Lưu văn bản web gốc vào bộ nhớ ngầm
        st.session_state.doc_contexts[st.session_state.current_chat] = raw_text_to_remember
        
    else:
        # Chat thường thì lấy trực tiếp nội dung người dùng chat
        final_prompt = content

    # xây dựng bộ nhớ lịch sử cho model
    messages = []
    
    # Lấy văn bản gốc (nếu có) từ bộ nhớ ngầm để làm System Context
    current_doc = st.session_state.doc_contexts.get(st.session_state.current_chat, "")
    
    system_msg = "Bạn là một trợ lý AI tiếng Việt. Hãy trả lời chính xác dựa trên ngữ cảnh được cung cấp."
    if current_doc:
        # Nếu hội thoại này có file/link, nhét toàn bộ nội dung gốc vào đây để model không quên
        system_msg += f"\n\nDưới đây là nội dung tài liệu gốc mà người dùng đang thao tác. Dựa vào nội dung này để trả lời mọi câu hỏi của người dùng:\n---\n{current_doc}\n---"
        
    messages.append({"role": "system", "content": system_msg})
    
    # Nạp lịch sử chat
    for msg in current_messages[:-1]:
        if msg["role"] == "assistant" and msg["content"].startswith("❌ "):
            continue
        messages.append({"role": msg["role"], "content": msg["content"]})
    
    # Nạp câu lệnh mới nhất
    messages.append({"role": "user", "content": final_prompt})

    # CHẠY MODEL
    with st.chat_message("assistant"):
        with st.spinner("Đang xử lý..."):
            try:
                response = llm.create_chat_completion(
                    messages=messages, max_tokens=512, temperature=0.3, top_p=0.9
                )
                summary = response["choices"][0]["message"]["content"].strip()
                current_messages.append({"role": "assistant", "content": summary})
            except Exception as e:
                current_messages.append({"role": "assistant", "content": f"❌ Lỗi LLM: {e}"})

# Thực thi model
if st.session_state.is_processing and st.session_state.pending_task:
    task = st.session_state.pending_task
    
    # Dùng try-finally để đảm bảo nếu bấm nút Stop, giao diện vẫn được mở khóa
    try:
        if task["type"] == "text":
            process_summary(task["content"], is_file=False)
        elif task["type"] == "file":
            file = task["file"]
            text = get_pdf_text(file) if file.type == "application/pdf" else get_docx_text(file)
            
            if "Lỗi đọc file" in text:
                current_messages.append({"role": "assistant", "content": f"❌ {text}"})
            else:
                process_summary(text, is_file=True)
            st.session_state[task["key"]] = True
    finally:
        # Giải phóng trạng thái và load lại trang để mở khóa giao diện
        st.session_state.is_processing = False
        st.session_state.pending_task = None
        st.rerun()

# nhận input từ người dùng
# Nếu có file mới gửi lên và hệ thống đang rảnh
if uploaded_file is not None:
    file_key = f"proc_{uploaded_file.name}_{st.session_state.current_chat}"
    if file_key not in st.session_state and not st.session_state.is_processing:
        user_msg = f"📁 Tóm tắt File: {uploaded_file.name}"
        current_messages.append({"role": "user", "content": user_msg})
        st.session_state.pending_task = {"type": "file", "file": uploaded_file, "key": file_key}
        st.session_state.is_processing = True
        st.rerun() # Load lại trang để khóa giao diện

# Nếu có chat nhập vào và hệ thống đang rảnh
prompt = st.chat_input("Dán link hoặc nội dung...", disabled=st.session_state.is_processing)
if prompt and not st.session_state.is_processing:
    current_messages.append({"role": "user", "content": prompt})
    st.session_state.pending_task = {"type": "text", "content": prompt}
    st.session_state.is_processing = True
    st.rerun() # Load lại trang để khóa giao diện

