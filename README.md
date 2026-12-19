# كاتب | Kateb

ينضم **Kateb** إلى اجتماعات Microsoft Teams بصفة ضيف بعد موافقة المشاركين. ينسخ الحوار بالعربية والإنجليزية ويعدّ محضرًا بالفصحى أو الإنجليزية. اضغط على «المصدر» لمراجعة القرار أو المهمة في نص الاجتماع.

Kateb is a local, single-user Teams meeting assistant. Schedule a guest, send one now, or import an existing Teams transcript. Review the speaker turns next to decisions, action owners, deadlines and open questions. Download UTF-8 text or choose **Print / Save PDF**.

[View fictional Arabic minutes and transcript (PDF)](docs/sample.pdf) · [Check Arabic accuracy](#check-arabic-accuracy)

![Arabic minutes and transcript for a fictional product launch meeting](docs/preview.png)

## Start locally

Use Python 3.11 or 3.12. Run these commands in a terminal.

```sh
git clone https://github.com/MHDKHAIR/alkateb.git
cd alkateb
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell users can instead run .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python run.py
```

Open **http://127.0.0.1:8000**. Select the sample meeting for a free walkthrough. The English switch changes the interface. The separate minutes language setting defaults to Arabic. The sample is hand-written and uses no APIs.

عند التشغيل الأول يُنشئ البرنامج ملف `.env`. أضف المفاتيح محليًا ثم أعد تشغيل البرنامج. اختر «اجتماع جديد» وأدخل رابط Teams وأسماء المتحدثين والمصطلحات الصعبة. اترك الموعد فارغًا للانضمام الآن. لاستيراد نص سابق اختر «استيراد نص».

## Connect services

The first run creates a private `.env` file. Edit it locally and restart with `python run.py`. Never paste secrets into issues, chat, source files or GitHub. These providers may charge for use.

| Workflow | What to configure |
| --- | --- |
| Sample | Nothing |
| Paste text or upload a Teams VTT | Set `OPENAI_API_KEY` from [OpenAI](https://platform.openai.com/api-keys). Use a model supporting structured outputs. |
| Teams attendance | Also set `RECALL_API_KEY` and the matching `RECALL_REGION` from [Recall.ai](https://www.recall.ai/). Use us-east-1, us-west-2, eu-central-1 or ap-northeast-1. |
| Speech recognition for Teams | Add a [Soniox](https://console.soniox.com) key with real-time speech access under **Transcription → Soniox** in the same Recall workspace. Match the streaming endpoint to the Soniox project's region. [Setup instructions](https://docs.recall.ai/docs/soniox). |

The setup indicator only checks whether the two local keys are present. Verify Soniox configuration and credit separately before scheduling. A Teams guest link alone cannot activate these services.

## Run a meeting

1. Obtain consent from the organizer and participants **before** sending Kateb. Tell them who processes the audio and transcript. Kateb requests a bilingual chat notice on joining. [Teams can disable chat for guests](https://docs.recall.ai/docs/sending-chat-messages), so notify everyone separately.
2. Choose **New meeting**. Paste a Teams join link. Select **Arabic + English** for code-switching or **العربية** for Arabic speech. Give names and terms separated by commas, for example `آلاء، مسار، Power BI`. Hints help spelling and do not identify speakers.
3. Leave the local time blank for immediate attendance or schedule at least ten minutes ahead. Each occurrence needs a separate submission. Scheduling happens at Recall. Closing the app does **not** cancel a bot. Use **Cancel meeting bot** or **Remove Kateb** on its detail page.
4. The organizer may need to admit **Kateb**. Guest restrictions can prevent joining. No camera or audio output is configured. Kateb exits after ten minutes waiting or alone at startup, ten seconds after everyone leaves, or four hours of recording.
5. Speech recognition runs during the call. The app retrieves the final transcript after the call, then prepares minutes. Keep the app running or restart promptly to retrieve results within the configured 48-hour Recall retention window. Retry a failed summary from the saved transcript without rejoining. Check the Recall dashboard before resubmitting an uncertain request.

For a meeting held without Kateb, import a UTF-8 Teams WebVTT file or paste one turn per line in the form `سارة: اتفقنا على تجربة محدودة`. Import needs only OpenAI. Plain text has no timestamps.

## Check Arabic accuracy

Real recognition depends on microphones, dialect, overlapping speech and speaker separation. Automated tests use fixtures and simulated providers. They do not measure real speech accuracy.

* With consent, read [the short Arabic script](tests/read-aloud.txt) in a private Teams test meeting using your usual accents. Try separate microphones. Include `مسار، آلاء، Power BI، Android` as terminology.
* Download Kateb's TXT and run `python check_arabic.py path/to/Kateb-test.txt`. For another short test use `--reference path/to/verbatim.txt` with spoken words only. Keep private files outside the repository.
* Compare the normalized word error rate across settings. Lower is better. The local comparison ignores punctuation, case, common vowel marks, tatweel, alef variants and Arabic-Indic versus Western digits. Written numbers and digits can still differ. It does not score who spoke or whether the minutes are correct.
* Check that ١٥٠٠ ريال is a **proposal**, the budget is **unapproved**, Sunday is the agreed trial start, آلاء owns Thursday's Power BI report, and خالد has no stated deadline. Check names, negations, dates and citations manually before distributing any minutes.

## Privacy and limits

This is a local pilot. Run one process on a trusted computer. Set `KATEB_PASSWORD` to require HTTP Basic login with username `kateb`. Keep the server on loopback. Do not expose it as a shared or public service. The app checks Recall status periodically for local use. For a hosted integration use [verified status webhooks](https://docs.recall.ai/docs/status-change-webhooks-setup-verification), authenticated per-user storage and HTTPS.

Recall receives the join URL and handles the meeting stream. Mixed video capture is disabled. Soniox processes audio. OpenAI receives transcript text, speaker labels and terms with storage disabled for the completion. Review each provider's processing region, retention and legal terms. A 48-hour Recall policy does not control retention elsewhere.

Local SQLite data in `data/` is unencrypted and persists until deleted. Use disk encryption. **Delete locally** removes the meeting row only. It does not erase exports, backups or third-party data. The app never automatically emails or posts minutes. Speaker names depend on Teams metadata and shared microphones can cause attribution errors. Source checks validate line numbers, not factual accuracy.

## Tests

```sh
python -m unittest discover -s tests -v
```

The offline suite covers Teams link validation, consent, scheduling, cancellation, joining and retrieval with mocked services, Arabic text and VTT parsing, long meetings, source checks, local access controls, retries and word error scoring.
