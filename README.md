# MediaStudio Normal (backend + front end ថ្មី)

**ដំឡើង (Windows, GPU)**: Python 3.10+ → `pip install -r requirements.txt` → ដំឡើង **PyTorch កំណែ CUDA** (មិនដូច្នោះ Demucs/OCR ប្រើ CPU) → ដាក់ Gemini key ក្នុងកម្មវិធី។
**បើក UI (HTML + JS + CSS)**: `python main.py` (ឬចុចពីរដង `run.bat`) → browser បើក `http://127.0.0.1:8765`។ ទំព័រដើមមានប៊ូតុង 2៖ **Normal** និង **Premium**។ Server ស្តាប់តែ 127.0.0.1 ហើយគ្រប់ការហៅត្រូវមាន token ចៃដន្យ។ មិនត្រូវការ framework ថ្មី (stdlib តែប៉ុណ្ណោះ)។
`frontend/` (PySide6) ជា window ចាស់ ជាជម្រើស។
**CLI**: `python -m normal.cli a.mp4 b.mp4 --out D:\Dubbed [--drive client_secret.json]`
**តេស្ត**: `python -m pytest tests -q`

## Google Drive
1. Google Cloud Console → បង្កើត project → បើក **Drive API** → OAuth consent → **OAuth client ID ប្រភេទ Desktop** → ទាញ `client_secret.json`។
2. ក្នុង UI ជ្រើស json + ឈ្មោះ folder → "ភ្ជាប់ Google Drive" (បើក browser ម្តងគត់; token រក្សាទុក)។
3. ឯកសារទាំងអស់ត្រូវ upload ទៅ folder នោះដោយឈ្មោះ = ចំណងជើង Hook។

## ទិន្នន័យ
Settings/key របស់ Normal នៅ `~\MediaStudioNormal` (ដាច់ពី app ចាស់ មិនប៉ះពាល់)។ Backend ចម្លងមកពី project របស់អ្នកតែម៉ូឌុលដែលត្រូវការ (`app/`, 36 ឯកសារ) ដោយកែតែ 2 default (`kaggle_demucs=False`, សំឡេង Piseth)។
## ធ្វើជា Setup.exe + ជូនដំណឹងកំណែថ្មី
`build_windows.bat lite` → `dist\MediaStudio_Setup_x.y.z.exe` ។ លម្អិត៖ `docs/BUILD_AND_UPDATE.md`។

## ឯកសារ
`main.py` = server + API; `web/` = index.html, app.js, style.css; `normal/` និង `premium/` = backend។

## Premium
(ថ្មី: clone លើ GPU ក្នុង PC មុន, character bible + series, Review/កែបន្ទាត់, Pilot 60 វិ, cache រួម → `docs/PREMIUM_WORKFLOW.md` ផ្នែក "បន្ថែមជុំទី 2")
ប៊ូតុង Premium នៅទំព័រដើម៖ ដាក់ Hugging Face token ច្រើន (វិលជារង្វង់), សំឡេងមនុស្សពិត (ប្រុស/ស្រី), ច្បាប់អារម្មណ៍/ល្បឿន។ `docs/PREMIUM_WORKFLOW.md`

ឯកសារ: `docs/WORKFLOW.md`, `docs/OPTIONS.md`, `docs/PREMIUM_WORKFLOW.md`
