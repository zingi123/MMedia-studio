# Auto Batch Dub — Normal: Workflow តាម function

> តេស្ត៖ `pytest tests/` ដំណើរការ flow ទាំងមូលជាមួយ engine ក្លែងក្លាយ (7 តេស្ត)។ **មិនទាន់សាកល្បង** ជាមួយ OCR/Gemini/edge-tts/Demucs/Drive ពិត ឬ Windows GUI ពិត។

## Batch (`normal/batch.py: run_batch`)
1. `BatchState` (`batch_state.json`) រក្សា queue/status ជា atomic។ ដំណើរការតាមលំដាប់ក្នុងបញ្ជី។
2. វីដេអូនីមួយៗ → `NormalPipeline.run()`។ error → `failed` ហើយបន្តវីដេអូបន្ទាប់។
3. ជុំទី 2 = សាកវីដេអូ `failed` ម្តងទៀត។ Resume = ជំហាន `done/review` ត្រូវរំលង។
4. ចុងក្រោយ `batch_report.txt`។

## ក្នុងវីដេអូមួយ (`normal/pipeline.py`)
| # | function | ធ្វើអ្វី |
|---|---|---|
| 0 | `Services.demucs_start` | Demucs local (GPU បើ CUDA) នៅ background។ គ្មាន Kaggle (`kaggle_demucs=False`) |
| 1 | `read_text` | OCR subtitle ចិន (ROI ស្វ័យប្រវត្តិ)។ គ្មានអត្ថបទ → បរាជ័យជាមួយហេតុផល |
| 2 | `fill_gaps` | `speech_intervals_ffmpeg` រកពេលមានសំឡេង → `find_gaps` (សំឡេងដែលគ្មានជួរ) → `fill_gaps` ឡើងជណ្តើរ៖ dense OCR (0.15 វិ) → wide + enhanced OCR។ គ្មាន → កត់ "unresolved" (មិនវិលរហូត) |
| 3 | `translate` | `translate_until_done` (Gemini retry + backoff មិនបោះបង់) |
| 4 | `review` | `judge.rule_flags` + `judge.judge` (LLM: ពេញន័យ? ខ្មែរនិយាយធម្មជាតិ? សព្វនាមអព្យាក្រឹតសម្រាប់សំឡេងប្រុសតែមួយ? ប្រវែងត្រូវ?) រហូត 2 ជុំ |
| 5 | `voices` | Piseth ×4 + cache (`audio_sig`) + retry 3 ជុំ (thread ថយពាក់កណ្តាល) → `fit` ល្បឿន 0.88–1.40 |
| 6 | `sync` | `syncguard.measure`: ចប់លើស slot, ខ្លីពេក, tempo, ចាប់ផ្តើមខុស (សំឡេងដើម)។ ជួរ `long` → LLM សរសេរខ្លី → voice ម្តងទៀត (រហូត 2 ជុំ) → `summary` (Sync score) |
| 7 | `package` | `naming.make_package`: `(រឿងពេញ) <hook>` + summary + keywords + hashtags (offline fallback មិន raise) |
| 8 | `export_all` | `build_voice_track` → រង់ចាំ Demucs → export តាមប្រភេទ។ ឈ្មោះ = ចំណងជើង (សម្អាតតួអក្សរមិនអនុញ្ញាតក្នុង Windows) + `.txt` (ចំណងជើង+description+hashtag) |
| 9 | `deliver` | local copy និង/ឬ Drive (`ensure_folder` + `upload` resumable, retry 3) |
Status: `done` បើ Sync passed (≥95% ហើយគ្មាន missing) ហើយគ្មាន note; បើមិនដូច្នោះ `review`។

## Sync Guard (កម្រិតជាការស្នើ — កែក្នុង `syncguard.LIMITS`)
ចាប់ផ្តើមខុស ≤ 0.15 វិ · ចប់លើស ≤ 0.30 វិ · សំឡេង/slot 0.80–1.05 · tempo ព្រមាន > 1.25 / ហួស > 1.40។

## ដែនកំណត់ពិត
- Lip-sync ដល់ frame មិនអាចធ្វើបាន (ចិន→ខ្មែរព្យាង្គខុសគ្នា)៖ គោលដៅ = នៅក្នុង window តួអង្គនិយាយ។ ការពិនិត្យចលនាមាត់ មិនមាន (ទុកឲ្យ Premium)។
- Speech detection ប្រើ FFmpeg silencedetect (ស្រាល) ដូច្នេះភ្លេងខ្លាំងអាចធ្វើឲ្យច្រឡំ។
- Gemini Vision rung និង Whisper rung សម្រាប់ចន្លោះ **មិនទាន់ដាក់** (មានតែ OCR 2 ជំហាន)។
- Time budget ក្នុងមួយជំហាន/rate limiter រួម/pipeline ជាន់គ្នា **មិនទាន់ដាក់**។
- Quota Gemini អស់ → `translate_until_done` រង់ចាំរហូត (Stop ដោយដៃ)។
- Drive `drive.file` ប្រើបានតែ folder ដែល app បង្កើត។ ចង់ប្រើ folder មានស្រាប់ → បើក Full access។
