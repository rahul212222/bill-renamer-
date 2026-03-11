"""
app.py — Medical Bill Renamer (Cloud/Web Version)
--------------------------------------------------
Upload PDFs → OCR extracts Bill Number → Download renamed ZIPs

Deploy to Render.com for free.
"""

from __future__ import annotations

import re
import os
import io
import uuid
import zipfile
import tempfile
from typing import Optional

from flask import Flask, request, jsonify, send_file, render_template_string
import pytesseract
from pdf2image import convert_from_path

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 MB max upload


# ── Core logic ────────────────────────────────────────────────────────────────

def extract_bill_number(pdf_path: str, pages_to_check: int = 3) -> Optional[str]:
    images = convert_from_path(pdf_path, first_page=1, last_page=pages_to_check)
    for image in images:
        text = pytesseract.image_to_string(image)
        match = re.search(r'Bill\s*No[.\s:]*([A-Z0-9]{2,}[\/\-][A-Z0-9\/\-]+)', text, re.IGNORECASE)
        if match:
            return match.group(1).strip()
        match = re.search(r'\b([A-Z]{2,6}\d{2,4}\/\d{4,6})\b', text)
        if match:
            return match.group(1).strip()
    return None


def safe_filename(bill_number: str) -> str:
    return re.sub(r'[\/\\:*?"<>|]', '_', bill_number)


# ── HTML ──────────────────────────────────────────────────────────────────────

HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Medical Bill Renamer</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
         background: #f5f7fa; color: #333; min-height: 100vh; }
  header { background: #1a73e8; color: white; padding: 20px 32px; }
  header h1 { font-size: 24px; font-weight: 700; }
  header p  { font-size: 13px; opacity: 0.85; margin-top: 4px; }
  .container { max-width: 900px; margin: 32px auto; padding: 0 20px; }
  .card { background: white; border-radius: 12px;
          box-shadow: 0 2px 10px rgba(0,0,0,.08); padding: 24px 28px; margin-bottom: 24px; }
  .card h2 { font-size: 16px; font-weight: 700; margin-bottom: 14px; color: #1a73e8; }
  .dropzone { border: 2px dashed #c5d0e0; border-radius: 10px; padding: 40px 20px;
              text-align: center; cursor: pointer; transition: all .2s;
              background: #fafcff; }
  .dropzone:hover, .dropzone.drag { border-color: #1a73e8; background: #e8f0fe; }
  .dropzone input { display: none; }
  .dropzone .icon { font-size: 40px; margin-bottom: 10px; }
  .dropzone p { color: #555; font-size: 15px; }
  .dropzone small { color: #999; font-size: 12px; }
  #fileList { margin-top: 14px; }
  .file-item { display: flex; align-items: center; gap: 10px; padding: 8px 12px;
               background: #f8f9fa; border-radius: 6px; margin-bottom: 6px; font-size: 13px; }
  .file-item .name { flex: 1; }
  .file-item .remove { color: #c5221f; cursor: pointer; font-weight: bold; font-size: 16px; }
  button.primary { background: #1a73e8; color: white; border: none; border-radius: 8px;
                   padding: 12px 32px; font-size: 15px; font-weight: 700; cursor: pointer; }
  button.primary:hover { background: #1557b0; }
  button.primary:disabled { background: #aaa; cursor: not-allowed; }
  progress { width: 100%; height: 8px; border-radius: 4px; margin: 14px 0 6px; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th { background: #f8f9fa; padding: 10px 12px; text-align: left;
       font-weight: 600; border-bottom: 2px solid #e8eaed; }
  td { padding: 9px 12px; border-bottom: 1px solid #f1f3f4; word-break: break-all; }
  tr.renamed  td { background: #f0faf2; }
  tr.notfound td { background: #fdf3f2; }
  .tag-ok  { color: #1e7e34; font-weight: 600; }
  .tag-err { color: #c5221f; font-weight: 600; }
  .download-btn { display: inline-block; margin-top: 16px; background: #34a853;
                  color: white; border: none; border-radius: 8px; padding: 12px 28px;
                  font-size: 15px; font-weight: 700; cursor: pointer; text-decoration: none; }
  .download-btn:hover { background: #2d8f47; }
  #status { font-size: 13px; color: #555; font-style: italic; margin-top: 8px; }
  .hidden { display: none; }
</style>
</head>
<body>
<header>
  <h1>&#128196; Medical Bill Renamer</h1>
  <p>Upload your bill PDFs &mdash; get them back renamed by Bill Number</p>
</header>

<div class="container">

  <!-- Upload card -->
  <div class="card">
    <h2>Step 1 &mdash; Upload your PDFs</h2>
    <div class="dropzone" id="dropzone" onclick="document.getElementById('fileInput').click()"
         ondragover="onDrag(event,true)" ondragleave="onDrag(event,false)" ondrop="onDrop(event)">
      <input type="file" id="fileInput" accept=".pdf" multiple onchange="addFiles(this.files)">
      <div class="icon">&#128196;</div>
      <p>Click to select or drag &amp; drop PDF files here</p>
      <small>Multiple files supported &bull; Max 50 MB total</small>
    </div>
    <div id="fileList"></div>
  </div>

  <!-- Process card -->
  <div class="card">
    <h2>Step 2 &mdash; Rename</h2>
    <button class="primary" id="processBtn" onclick="processFiles()" disabled>
      &#9654; Rename All
    </button>
    <progress id="progress" value="0" max="1" class="hidden"></progress>
    <div id="status"></div>
  </div>

  <!-- Results card -->
  <div class="card hidden" id="resultsCard">
    <h2>Step 3 &mdash; Results</h2>
    <table>
      <thead>
        <tr><th>#</th><th>Original</th><th>Bill Number</th><th>Renamed To</th><th>Status</th></tr>
      </thead>
      <tbody id="resultsBody"></tbody>
    </table>
    <a id="downloadBtn" class="download-btn hidden" href="#" onclick="downloadZip()">
      &#8681; Download Renamed PDFs (ZIP)
    </a>
  </div>

</div>

<script>
let selectedFiles = [];
let sessionId = null;

function onDrag(e, active) {
  e.preventDefault();
  document.getElementById('dropzone').classList.toggle('drag', active);
}

function onDrop(e) {
  e.preventDefault();
  onDrag(e, false);
  addFiles(e.dataTransfer.files);
}

function addFiles(files) {
  for (const f of files) {
    if (f.name.toLowerCase().endsWith('.pdf') && !selectedFiles.find(x => x.name === f.name)) {
      selectedFiles.push(f);
    }
  }
  renderFileList();
}

function removeFile(name) {
  selectedFiles = selectedFiles.filter(f => f.name !== name);
  renderFileList();
}

function renderFileList() {
  const list = document.getElementById('fileList');
  list.innerHTML = selectedFiles.map(f =>
    '<div class="file-item"><span class="icon">&#128196;</span>' +
    '<span class="name">' + f.name + '</span>' +
    '<span class="remove" onclick="removeFile(\\'' + f.name + '\\')">&#10005;</span></div>'
  ).join('');
  document.getElementById('processBtn').disabled = selectedFiles.length === 0;
}

async function processFiles() {
  if (selectedFiles.length === 0) return;

  const btn      = document.getElementById('processBtn');
  const progress = document.getElementById('progress');
  const status   = document.getElementById('status');

  btn.disabled = true;
  progress.classList.remove('hidden');
  progress.max   = selectedFiles.length;
  progress.value = 0;
  document.getElementById('resultsCard').classList.add('hidden');
  document.getElementById('downloadBtn').classList.add('hidden');

  // Upload all files
  status.textContent = 'Uploading files...';
  const formData = new FormData();
  for (const f of selectedFiles) formData.append('files', f);

  const uploadRes  = await fetch('/upload', { method: 'POST', body: formData });
  const uploadData = await uploadRes.json();
  if (uploadData.error) { alert(uploadData.error); btn.disabled = false; return; }

  sessionId = uploadData.session_id;
  const files = uploadData.files;

  // Process each file
  const tbody = document.getElementById('resultsBody');
  tbody.innerHTML = '';
  document.getElementById('resultsCard').classList.remove('hidden');

  let renamed = 0, notFound = 0;

  for (let i = 0; i < files.length; i++) {
    status.textContent = 'Processing ' + (i+1) + ' of ' + files.length + '...';

    const res = await fetch('/process', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, filename: files[i] })
    });
    const d = await res.json();

    const tr = document.createElement('tr');
    tr.className = d.status === 'renamed' ? 'renamed' : 'notfound';
    tr.innerHTML =
      '<td>' + (i+1) + '</td>' +
      '<td>' + d.original + '</td>' +
      '<td>' + (d.bill !== '—' ? d.bill : '<span style="color:#aaa">—</span>') + '</td>' +
      '<td>' + d.new + '</td>' +
      '<td>' + (d.status === 'renamed'
        ? '<span class="tag-ok">&#10003; Renamed</span>'
        : '<span class="tag-err">&#9888; Not found</span>') + '</td>';
    tbody.appendChild(tr);

    if (d.status === 'renamed') renamed++; else notFound++;
    progress.value = i + 1;
  }

  status.textContent = 'Done — ' + renamed + ' renamed, ' + notFound + ' skipped.';
  btn.disabled = false;
  if (renamed > 0) document.getElementById('downloadBtn').classList.remove('hidden');
}

async function downloadZip() {
  if (!sessionId) return;
  window.location.href = '/download/' + sessionId;
}
</script>
</body>
</html>"""


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/upload", methods=["POST"])
def upload():
    files = request.files.getlist("files")
    if not files:
        return jsonify({"error": "No files uploaded."}), 400

    session_id = str(uuid.uuid4())
    session_dir = os.path.join(tempfile.gettempdir(), "billrenamer_" + session_id)
    os.makedirs(session_dir, exist_ok=True)

    saved = []
    for f in files:
        if f.filename.lower().endswith(".pdf"):
            safe = re.sub(r'[^\w\-. ]', '_', f.filename)
            path = os.path.join(session_dir, safe)
            f.save(path)
            saved.append(safe)

    return jsonify({"session_id": session_id, "files": saved})


@app.route("/process", methods=["POST"])
def process():
    data       = request.get_json()
    session_id = data.get("session_id", "")
    filename   = data.get("filename", "")

    session_dir = os.path.join(tempfile.gettempdir(), "billrenamer_" + session_id)
    pdf_path    = os.path.join(session_dir, filename)

    if not os.path.isfile(pdf_path):
        return jsonify({"original": filename, "new": "—", "bill": "—", "status": "not_found"})

    bill_number = extract_bill_number(pdf_path)
    if not bill_number:
        return jsonify({"original": filename, "new": "—", "bill": "—", "status": "not_found"})

    new_name = safe_filename(bill_number) + ".pdf"
    new_path = os.path.join(session_dir, new_name)

    # Avoid overwrite
    if os.path.exists(new_path) and new_path != pdf_path:
        base = safe_filename(bill_number)
        counter = 1
        while os.path.exists(new_path):
            new_name = "{}_{}.pdf".format(base, counter)
            new_path = os.path.join(session_dir, new_name)
            counter += 1

    os.rename(pdf_path, new_path)
    return jsonify({"original": filename, "new": new_name, "bill": bill_number, "status": "renamed"})


@app.route("/download/<session_id>")
def download(session_id):
    session_dir = os.path.join(tempfile.gettempdir(), "billrenamer_" + session_id)
    if not os.path.isdir(session_dir):
        return "Session not found", 404

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for fname in os.listdir(session_dir):
            if fname.lower().endswith(".pdf"):
                zf.write(os.path.join(session_dir, fname), fname)

    zip_buffer.seek(0)
    return send_file(zip_buffer, mimetype="application/zip",
                     as_attachment=True, download_name="renamed_bills.zip")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
