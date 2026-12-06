const drop = document.getElementById("drop");
const input = document.getElementById("file");
const preview = document.getElementById("preview");
const btn = document.getElementById("btn");
const statusEl = document.getElementById("status");
const kwBox = document.getElementById("kwbox");
const kwInput = document.getElementById("kwinput");
const reBtn = document.getElementById("rebtn");
const rawBox = document.getElementById("rawbox");
const rawText = document.getElementById("rawtext");

let currentFile = null;

function setStatus(message) {
  statusEl.textContent = message;
}

function googleUrl(query) {
  return "https://www.google.com/search?q=" + encodeURIComponent(query);
}

function setFile(file) {
  if (!file || !file.type.startsWith("image/")) {
    setStatus("Vui lòng chọn một file ảnh (JPG, PNG, WebP...).");
    return;
  }

  currentFile = file;

  if (preview.src) {
    URL.revokeObjectURL(preview.src);
  }

  preview.src = URL.createObjectURL(file);
  preview.hidden = false;
  btn.disabled = false;
  kwBox.hidden = true;
  rawBox.hidden = true;
  setStatus('Đã chọn ảnh. Bấm "Tìm kiếm bằng OCR" để bắt đầu.');
}

// ---------- Chọn / thả ảnh ----------
drop.addEventListener("click", () => input.click());

drop.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    input.click();
  }
});

input.addEventListener("change", () => setFile(input.files[0]));

["dragenter", "dragover"].forEach((name) => {
  drop.addEventListener(name, (event) => {
    event.preventDefault();
    drop.classList.add("over");
  });
});

["dragleave", "drop"].forEach((name) => {
  drop.addEventListener(name, (event) => {
    event.preventDefault();
    drop.classList.remove("over");
  });
});

drop.addEventListener("drop", (event) => setFile(event.dataTransfer.files[0]));

// Thả ảnh trượt ra ngoài ô thì không để trình duyệt mở ảnh thay trang
["dragover", "drop"].forEach((name) => {
  window.addEventListener(name, (event) => event.preventDefault());
});

// ---------- Tìm lại với keyword đã sửa ----------
function searchAgain() {
  const query = kwInput.value.trim();
  if (query) window.open(googleUrl(query), "_blank", "noopener");
}

reBtn.addEventListener("click", searchAgain);
kwInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") searchAgain();
});

// ---------- Nút "Tìm kiếm bằng OCR" ----------
btn.addEventListener("click", async () => {
  if (!currentFile) return;

  // // Mở tab ngay khi người dùng click để trình duyệt không chặn popup.
  // const searchTab = window.open("about:blank", "_blank");
  // try {
  //   if (searchTab) searchTab.document.body.textContent = "Đang đọc ảnh bằng OCR...";
  // } catch (_) {}

  btn.disabled = true;
  kwBox.hidden = true;
  rawBox.hidden = true;
  setStatus("Đang đọc ảnh bằng OCR (có thể mất vài chục giây)...");

  try {
    const formData = new FormData();
    formData.append("file", currentFile);

    const response = await fetch("/api/ocr", { method: "POST", body: formData });

    if (!response.ok) {
      let detail = response.statusText;
      try {
        detail = (await response.json()).detail || detail;
      } catch (_) {}
      throw new Error(detail);
    }

    const data = await response.json();
    const query = (data.query || "").trim();

    rawText.textContent =
      "Chính: " + (data.title || "(không có)") + "\n" +
      "Phụ: " + (data.extra || "(không có)") + "\n\n" +
      "Toàn bộ chữ OCR: " + ((data.all_text || []).join(" | ") || "(không có)");
    rawBox.hidden = false;

    if (!query) {
      // if (searchTab) searchTab.close();
      setStatus("OCR không đọc được keyword nào. Thử ảnh rõ hơn, hoặc nhìn mục \"Chữ OCR đọc được\" bên dưới.");
      return;
    }

    kwInput.value = query;
    kwBox.hidden = false;

    setStatus("Đã rút trích được Keywords.");
  } catch (error) {
    // if (searchTab) searchTab.close();
    setStatus("Lỗi: " + error.message);
  } finally {
    btn.disabled = false;
  }
});