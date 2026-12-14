# បង្កើត Setup.exe + ដំឡើងលើ PC ផ្សេង + ជូនដំណឹងកំណែថ្មី

> **ស្ថានភាពពិត**៖ ខ្ញុំ build ពិតលើ Linux ជាមួយ PyInstaller ហើយសាកដំណើរការកម្មវិធីដែល build រួច (ping, ទំព័រ, API, update check, បើកម្តងពីរ, quit) → ដំណើរការ។ **មិនទាន់បាន build `.exe` លើ Windows ពិតទេ** ហើយ Inno Setup, GitHub Actions, OCR/tkinter ក្នុង exe និង Full edition (torch) ក៏មិនទាន់សាកដែរ។ ត្រូវ build លើ Windows មួយដងរបស់អ្នកដើម្បីផ្ទៀងផ្ទាត់។

## 1. ពីរ edition
| | **Lite** | **Full** |
|---|---|---|
| មាន | Normal (OCR + Piseth + Gemini + Drive), FFmpeg ភ្ជាប់មកជាមួយ | + Premium, Demucs, Whisper, pyannote, clone លើ GPU |
| ទំហំ | ប្រហែលរាប់រយ MB | **ច្រើន GB** (torch + CUDA) |
| build នៅ | PC ណាក៏បាន ឬ GitHub Actions | លើ PC GPU របស់អ្នក (`build_windows.bat full`) |
| PC គោលដៅ | គ្មានអ្វីទៀត | ត្រូវមាន driver NVIDIA |
Lite បង្ហាញ "ត្រូវការ Full edition" លើប៊ូតុង Premium ហើយ Preflight បដិសេធមិនឲ្យចាប់ផ្តើម។ GitHub Release ទទួលឯកសារ ≤ 2 GB ដូច្នេះ Full ត្រូវដាក់លើ Drive/host ផ្ទាល់ខ្លួន។

## 2. Build (ម្តង)
1. ដំឡើង Python 3.11 និង Inno Setup៖ `winget install JRSoftware.InnoSetup`
2. ក្នុង folder គម្រោង៖ `build_windows.bat lite` (ឬ `full`)
3. លទ្ធផល៖ `dist\MediaStudio_Setup_<version>.exe` — ឯកសារតែមួយនេះផ្ញើទៅ PC ផ្សេង ចុចពីរដង ដំឡើងបាន។
- ដំឡើងក្នុង `%LOCALAPPDATA%\Programs\MediaStudio` **មិនត្រូវការ admin** (ដូច្នេះ update ស្ងាត់ៗបាន)។ ទិន្នន័យ/key/voices នៅ `~\MediaStudioNormal` មិនបាត់ពេល update។
- **Windows SmartScreen / antivirus** អាចព្រមាន ព្រោះគ្មាន code-signing certificate។ ដំណោះស្រាយពិតគឺទិញ certificate ហើយ sign `MediaStudio.exe` និង setup។

## 3. កំណត់កន្លែងពិនិត្យកំណែ (ជ្រើស 1)
- **GitHub**៖ ដាក់ `GITHUB_REPO = "ឈ្មោះ/repo"` ក្នុង `normal/version.py` មុន build ឬដាក់ `update.json` ({"github_repo": "..."}) ក្បែរ exe / ក្នុង `~\MediaStudioNormal`។ App អាន "latest release" ហើយរក `.exe` ដែលមាន "setup" ក្នុងឈ្មោះ។
- **Host ផ្ទាល់ខ្លួន**៖ `{"manifest_url": "https://.../latest.json"}`។ ទម្រង់ឯកសារ៖ `packaging/latest.json.example`។ បង្កើតដោយ `python packaging\make_manifest.py <setup.exe> <url> "notes" > latest.json` (គណនា SHA-256 ឲ្យ)។
- ឬ env `MEDIASTUDIO_UPDATE_URL`។

## 4. ចេញកំណែថ្មី
1. កែ `APP_VERSION` ក្នុង `normal/version.py` (ទី "1.1.0")។
2. `build_windows.bat lite` → upload `MediaStudio_Setup_1.1.0.exe` + `latest.json`។
3. **ឬ GitHub Actions**៖ `git tag v1.1.0 && git push --tags` → workflow `.github/workflows/release.yml` តេស្ត, build Lite, បង្កើត Release ជាមួយ installer + latest.json (workflow ឈប់ បើ tag ≠ `APP_VERSION`)។

## 5. ភ្ញៀវឃើញអ្វី
- ពេលបើក និងរៀងរាល់ 3 ម៉ោង app សួរ manifest (cache 6 ម៉ោង; គ្មានអ៊ីនធឺណិត = គ្មានការជូនដំណឹង មិន crash)។
- ប្រសិនបើកំណែថ្មីជាង → **បាណ័រ "មានកំណែថ្មី v1.1.0"** ជាមួយ notes, ប៊ូតុង "ទាញយក + ដំឡើង", "មើលព័ត៌មាន", "ពេលក្រោយ" (លាក់កំណែនោះ)។ ប៊ូតុង "↻ កំណែ" ពិនិត្យដោយដៃ។
- ទាញយកតែ **https**, ផ្ទៀងផ្ទាត់ **SHA-256** (ខុស = លុប ហើយមិនដំឡើង), ដំឡើងស្ងាត់ (`/SILENT`) បិទ app ចាស់ ហើយបើកថ្មីឡើងវិញ។ មិនដំឡើងពេលមាន batch កំពុងរត់។
- `min_supported` ក្នុង latest.json៖ កំណែចាស់ជាងនេះ → បាណ័រក្រហម គ្មានប៊ូតុង "ពេលក្រោយ"។
- App ស្តាប់ 127.0.0.1 តែប៉ុណ្ណោះ; ប៊ូតុង "⏻ បិទ" បិទ server; ចុច exe ម្តងទៀតពេលកំពុងរត់ = បើក browser ឡើងវិញ។ បញ្ហា → `~\MediaStudioNormal\logs\app.log`។

## 6. ពិនិត្យលើ PC ពិតមួយដងមុនចែកចាយ
ដំឡើង Setup លើ PC ស្អាត → ដាក់ Gemini key → Preflight → dub វីដេអូខ្លី → ប្តូរ `APP_VERSION` ទៅខ្ពស់ជាង build ថ្មី → ពិនិត្យថាបាណ័រ និងការដំឡើងដោយស្វ័យប្រវត្តិដំណើរការ។

---
# បញ្ជីពិនិត្យ "ចែកទៅ PC ផ្សេង + update បាន"

**ខ្ញុំបានផ្ទៀងផ្ទាត់ (Linux, កម្មវិធីដែល build ដោយ PyInstaller)**៖ កំណែ 1.0.0 ឃើញ manifest 1.1.0 (notes ខ្មែរត្រូវ) → ទាញយក 3 MB → SHA-256 ត្រូវ → ស្ថានភាព "ready"; checksum ខុស = ត្រូវបដិសេធ (តេស្ត); font ខ្មែរ (Noto Sans Khmer, OFL) ភ្ជាប់ក្នុង bundle ដូច្នេះ subtitle burn មិនពឹង font របស់ PC ផ្សេង; ID ឈ្មោះ installer, manifest និង updater ស៊ីគ្នា (តេស្ត `test_release.py`)។
**មិនទាន់បានផ្ទៀងផ្ទាត់ (ត្រូវសាកលើ Windows)**៖ build `.exe`, Inno Setup, `taskkill`/restart ក្រោយ update ស្ងាត់, GitHub Actions, OCR model ក្នុង exe, ប៊ូតុងជ្រើសឯកសារ (tkinter), Full edition។

ធ្វើតាមលំដាប់នេះម្តង (≈ 30 នាទី)៖
1. កំណត់ប្រភព update៖ `GITHUB_REPO` ក្នុង `normal/version.py` **ឬ** បង្កើត `packaging\update.json` (`{"github_repo":"ឈ្មោះ/repo"}`) — `build_windows.bat` ព្រមាន "UPDATE SOURCE: NONE" បើភ្លេច ហើយ installer ដាក់ `update.json` ទៅ `{app}` ឲ្យ។
2. `build_windows.bat lite` → ដំឡើង `dist\MediaStudio_Setup_1.0.0.exe` លើ **PC ស្អាតមួយ** (គ្មាន Python/FFmpeg)។ បើកកម្មវិធី → Preflight ត្រូវមាន ✓ FFmpeg។
3. dub វីដេអូខ្លី → ពិនិត្យ subtitle ខ្មែរ burn មើលឃើញ។
4. ចេញកំណែ 1.0.1៖ `python packaging\bump_version.py 1.0.1` (កែ version + តេស្ត + ប្រាប់ពាក្យបញ្ជា) → build/tag → upload `Setup` + `latest.json`។
5. លើ PC ស្អាត ចុច "↻ កំណែ" → ត្រូវឃើញ "មានកំណែថ្មី v1.0.1" → "ទាញយក + ដំឡើង" → app បិទ ហើយបើកថ្មី (ត្រូវមាន `v1.0.1` ក្បែរ logo)។
បើជំហាន 5 បរាជ័យ សូមផ្ញើ `~\MediaStudioNormal\logs\app.log` និងសារ error។
