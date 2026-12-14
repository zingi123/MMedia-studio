# Auto Batch Dub — Premium: Workflow

> តេស្ត៖ `pytest tests` (14 តេស្តជាប់ ជាមួយ engine ក្លែងក្លាយ)។ **មិនទាន់សាកល្បង** ជាមួយ Smart Script/pyannote, Hugging Face Space, សំឡេង clone ខ្មែរ, ឬ GPU ពិត។

## ខុសពី Normal យ៉ាងណា
| | Normal | Premium |
|---|---|---|
| ប្រភពបន្ទាត់ | OCR (ចាប់ផ្តើម = អក្សរលេចឡើង, ចប់ = រលត់) | **សំឡេង** (Smart Script): បន្ទាត់ថ្មីពេល ①តួអង្គប្តូរ ②ផ្អាក ≥ `pause_split` (0.9 វិ) ③អារម្មណ៍ប្តូរ ④វែងជាង `max_line` |
| អក្សរ | OCR | OCR ជំនួស Whisper (បើស្រដៀង ≥ 0.45; បើមិនដូច → ទុក Whisper + ទង់ជម្លោះ) ហើយ subtitle មួយបន្ទាត់ដែលគ្របលើបន្ទាត់ច្រើន ត្រូវកាត់តាមវណ្ណយុត្តិតាមសមាមាត្រ |
| ការខ្វល់ | ពេញលេញឬអត់ | ប្រុស/ស្រី, អារម្មណ៍, តួអង្គ, ល្បឿននិយាយត្រូវនឹងដើម |
| សំឡេង | Piseth (edge-tts) | **សំឡេងមនុស្សពិត clone** តាមតួអង្គ (ប្រុស/ស្រី) |

## Hugging Face token ring (`premium/tokens.py`, `premium/cloner.py`)
1. ប្រើ token #1 រហូតដល់ error quota (`quota / exceeded / 429 / zerogpu`) → កត់ម៉ោងរង់ចាំ (ប្រើ "Try again in H:MM:SS" ក្នុង error បើមាន បើមិនមាន 30 នាទី) → ប្តូរទៅ #2 ... → ចុងក្រោយ → **ត្រឡប់ទៅ #1** ពេល quota ត្រឡប់មកវិញ។
2. បើអស់គ្រប់ token → រង់ចាំរហូតដល់ token ដំបូងត្រឡប់មក (Stop បាន)។
3. token មិនត្រឹមត្រូវ (401) → បិទ token នោះ។ Space គាំង/ងងុយដេក → សាកម្តងទៀត។
4. ឃ្លាដែលជួប quota ត្រូវសាកម្តងទៀតដោយ token បន្ទាប់ មិនបាត់។
5. `hf_pool.json` រក្សាតែ hash របស់ token (មិនរក្សា token)។ token នៅក្នុង keyring/secrets។

## Flow ក្នុងវីដេអូមួយ (`premium/pipeline.py`)
| # | ធ្វើអ្វី |
|---|---|
| ① | `analyze` = Smart Script (Whisper + pyannote + ភេទ + emotion) កាត់តាមច្បាប់ខាងលើ |
| ② | `merge_fragments` ភ្ជាប់បំណែកតូចៗនៃប្រយោគដដែល (តួអង្គ+អារម្មណ៍ដូចគ្នា, ផ្អាកតិច) កុំភ្ជាប់ឆ្លងតួអង្គ/អារម្មណ៍ |
| ② | `fuse_ocr` អក្សរលើអេក្រង់ត្រឹមត្រូវ |
| ③ | `direct` AI Director៖ merge ប្រយោគដែលខាត់, ភេទ (បំពេញតែពេលមិនស្គាល់ មិនបដិសេធសំឡេង), អារម្មណ៍ដែលខុសច្បាស់ |
| ④ | `VoiceLibrary.assign` តួអង្គ 1 = សំឡេង 1 តាមភេទ (កំណត់ដោយដៃបាន) ព្រមាន បើខ្វះភេទ/ចែករំលែក |
| ⑤ | Translate (retry រហូត) → `judge` (ប្រុស: បាទ / ស្រី: ចាស ត្រូវតាមភេទតួអង្គ) |
| ⑥ | Clone ម្តងមួយបន្ទាត់ ជាមួយ style ស្រាល + cache |
| ⑦ | `plan_tempos`៖ ល្បឿនតាមសំឡេងដើម ក្នុង 0.9–1.25 មិនអូស មិនប្រញាប់ពេក; តួអង្គតែមួយ ល្បឿនប្តូរ ≤ 0.12 រវាងបន្ទាត់ជិតគ្នា; វែងពេក → AI សរសេរខ្លី → clone ម្តងទៀត (2 ជុំ) |
| ⑧ | Sync Guard + ចំណងជើង Hook/description/hashtag + export + Drive (ដូច Normal) |

## ច្បាប់អារម្មណ៍ (ស្រាល ជានិច្ច)
`calm_style(label, strength)`: **មិនប្រើកម្រិតខ្លាំងនៃដើមទេ**។ Angry/Shouting → "firm, restrained"/"firm"; Crying → "sad, soft"; Normal/Calm → គ្មាន style។ Neutral (0) = គ្មាន style ទាំងអស់។

## សិទ្ធិ/ហានិភ័យ
- Style text ត្រូវដាក់ក្នុងវង់ក្រចក `(…)` ដែល **VoxCPM2** យល់ជាការណែនាំ។ Space ផ្សេងអាចអានវាឮ → ជ្រើស Neutral។
- គុណភាពខ្មែរ clone ពឹង Space ដែលអ្នកប្រើ → សាក "▶ សាកសំឡេង" មុន batch។
- ការប្រើ token ច្រើនដើម្បីបន្តហួស quota ឥតគិតថ្លៃ អាចប្រឆាំងលក្ខខណ្ឌ Hugging Face → ពិនិត្យលក្ខខណ្ឌ ហើយប្រើតែ account របស់អ្នកផ្ទាល់។
- pyannote ត្រូវការ token ដែលបានទទួលលក្ខខណ្ឌ model។ Premium ធ្ងន់ (Whisper+pyannote+emotion លើ GPU)។
- មិនទាន់ដាក់៖ ពិនិត្យចលនាមាត់, Gemini Vision rung, time budget/rate limiter រួម។

---
# បន្ថែមជុំទី 2 (Normal + Premium ទាំងពីរ លើកលែងដែលសម្គាល់)

| មុខងារ | ទីតាំង | ធ្វើអ្វី |
|---|---|---|
| **Clone លើ GPU ក្នុង PC មុន** (Premium) | `premium/cloner.py` `mode=local_first` | ប្រើ VoxCPM2 លើ GPU (គ្មាន quota)។ បរាជ័យ 2 ដងជាប់គ្នា → ប្តូរទៅ HF token ring ជាបម្រុង។ ជម្រើស: `hf_only`, `local_only` |
| **Character bible** (Premium) | `premium/bible.py` | មុនបកប្រែ៖ LLM សរសេរតួអង្គ (ភេទ អាយុ តួនាទី កម្រិតសុភាព របៀបហៅគ្នា) + ឈ្មោះ → ផ្ញើទៅ prompt បកប្រែ (`glossary`) និង judge។ ខ្មែរពឹងលើសព្វនាម/កម្រិតពាក្យ |
| **Series memory** (Premium) | `normal/series.py` | ឈ្មោះ series តែមួយ = ឈ្មោះតួអង្គសរសេរខ្មែរដូចគ្នាគ្រប់ភាគ (ភាគមុនឈ្នះជានិច្ច) → `~/MediaStudioNormal/series/<ឈ្មោះ>/glossary.json` |
| **Review** | `normal/review.py`, `frontend/review_dialog.py`, `NormalPipeline.redo_lines/reexport` | script រក្សាទុក `project.json` ក្នុងវីដេអូនីមួយៗ។ ទំព័រ Review បង្ហាញបន្ទាត់មានបញ្ហាមុន (sync/ជម្លោះអក្សរ/តួអង្គមិនច្បាស់) → កែខ្មែរ → **បង្កើតសំឡេងតែបន្ទាត់ដែលកែ** → Export ឡើងវិញ |
| **Pilot 60 វិ** | `normal/pilot.py` | dub 60 វិនាទីដំបូងនៃវីដេអូទី 1 ក្នុង folder `pilot/` (មិនប៉ះ folder ពិត) → ស្តាប់ → បន្ត ឬបោះបង់ |
| **Cache សំឡេងរួម** | `NormalPipeline.cache` | ឃ្លា+សំឡេង+style ដដែល (បាទ, អូ, ...) មិនបង្កើតពីរដងឆ្លងវីដេអូ (`~/MediaStudioNormal/cache`) |
| **ចំណងជើង 3 ជម្រើស** | `naming.make_package` | ចំណងជើងទី 1 ប្រើ; ជម្រើស 2 ផ្សេងទៀតសរសេរក្នុង `.txt` |
| **កត់ពេលជំហាន** | `result["timings"]` | `text / gaps / translate / judge / voices / sync / title / export` ក្នុង log និង state |

ការកែក្នុង `app/` ដែលចម្លង៖ `auto_dub_nor.translate_until_done` បន្ថែមប៉ារ៉ាម៉ែត្រ `glossary` (បញ្ជូនបន្តទៅ `translate_cues`)។
**មិនបានធ្វើ**: ប៉ាន់ស្មាន quota (អ្នកថាមិនត្រូវការ), ពិនិត្យភាពស្រដៀង clone, ducking/loudness, សំឡេងសើច/យំ, សំឡេងនិយាយជាន់គ្នា, បង្កើតច្រើនឃ្លាក្នុងការហៅម្តង។
