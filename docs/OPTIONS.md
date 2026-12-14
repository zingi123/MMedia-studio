# ជម្រើស (Options) — សួរម្តងមុន Start

| ជម្រើស | ន័យ | លំនាំដើម | Key |
|---|---|---|---|
| វីដេអូ | បញ្ជីតាមលំដាប់ដែលអ្នកដាក់ (មិនតម្រៀបស្ងាត់ៗ) | — | — |
| Export | `sub_voice` វីដេអូ+សំឡេង+អក្សរខ្មែរ · `voice` វីដេអូ+សំឡេង · `audio` MP3 | sub_voice | `exports` |
| Destination | `local` folder ក្នុង PC ឬ `drive` | local | `dest` |
| Folder | folder ក្នុង PC (ជា folder ធ្វើការ/ច្បាប់ចម្លង) | — | `out_dir` |
| Drive folder | ឈ្មោះ folder ក្នុង Drive; id ត្រូវចងចាំក្រោយ upload ដំបូង | MediaStudio Normal | `drive_folder`, `drive_folder_id` |
| Drive full access | បិទ = scope `drive.file` (app ឃើញតែ folder/ឯកសារដែលខ្លួនបង្កើត); បើក = scope `drive` (folder ណាក៏បាន) | បិទ | `drive_full_access` |
| Drive client json | OAuth Desktop client ពី Google Cloud Console | — | `drive_client_secret` |
| រក្សាច្បាប់ចម្លងក្នុង PC | បន្ថែមលើ Drive | បើក | `keep_local` |
| Demucs | រក្សាភ្លេង/សំឡេងបរិយាកាសដើម (local) | បើក | `demucs` |
| Title AI | ចំណងជើង Hook + description + hashtag ដោយ LLM | បើក | `title_ai` |
| Prefix | ចំណងជើង = `(រឿងពេញ) <hook>` | (រឿងពេញ) | `title_prefix` |
| Title max | ប្រវែងអតិបរមា (កាត់ hook មិនកាត់ prefix) | 100 | `title_max` |
| Base hashtags | ដាក់ជានិច្ច | #រឿងពេញ | `base_hashtags` |
| Hashtags max | ចំនួនអតិបរមា | 12 | `hashtags_max` |
| ពេលចប់ | stay / sleep / shutdown (ព្រមាន 60 វិ មានប៊ូតុង Cancel) | stay | `after` |
| សំឡេង | Normal = Piseth តែមួយ | km-KH-PisethNeural | `voice` |
| TTS threads | ព្រមគ្នា (ថយពាក់កណ្តាលពេលបរាជ័យ) | 4 | `tts_threads` |
| ភាសាប្រភព OCR | `ch` | ch | `src_lang` |

ជម្រើសត្រូវរក្សាទុកក្នុង `~/MediaStudioNormal/normal_options.json`។
