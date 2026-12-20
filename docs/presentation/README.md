# عرض المشروع (Task 8)

| الملف | وش فيه |
|---|---|
| [HBntory.pptx](HBntory.pptx) | الشرائح العشر: ثيم مستودع وشحنات. العنوان ملصق شحنة، ورقم الشريحة رقم تتبع `HB-SLIDE-nn` |
| [slides/](slides/) | كل شريحة كصورة PNG، احتياطاً إذا PowerPoint ما اشتغل |
| [SCRIPT.md](SCRIPT.md) | تقسيم الـ10 دقايق على A وB وC، والكلام لكل شريحة، وخطوات الديمو بالضبط، والخطة البديلة، وقائمة التحقق قبل العرض، وطريقة تسجيل الفيديو الاحتياطي |
| [QA.md](QA.md) | 26 سؤال متوقع مع إجابات قصيرة |
| [src/build_deck.js](src/build_deck.js) | السكربت اللي يبني الشرائح (`pptxgenjs`) |

## سكربتات يوم العرض (من جذر المشروع)

| السكربت | وش يسوي |
|---|---|
| `powershell -ExecutionPolicy Bypass -File .\scripts\demo-start.ps1` | يشغّل كل شي:<br>- Docker Desktop إذا كان متوقف.<br>- يقرأ المزوّد من `LLM_PROVIDER` في `.env`.<br>- `docker compose up -d`.<br>- مع `groq`: ما يشغّل Ollama، ويتأكد من المفتاح بسؤال واحد بس.<br>- مع `ollama`: يشغّل Ollama ويسخّنه بسؤال.<br>- ينتظر الخدمات الست تصير healthy.<br>- يطبع **"جاهز للعرض"**.<br>`-NoWarmup` (أو `-SkipWarmup`): بدون أي سؤال للنموذج.<br>`-UseOllama`: تبديل طوارئ للمحلي (يغيّر `.env`، ويعيد تشغيل `ai_service`، ويشغّل Ollama).<br>`-UseGroq`: يرجع للسحابي |
| `powershell -ExecutionPolicy Bypass -File .\scripts\demo-reset.ps1` | يرجّع المستخدمين والمخزون لبيانات الـseed، بعد ما يطلب كتابة `yes`:<br>- يحذف المستخدمين اللي انضافوا بعد الـseed.<br>- يرجّع موظفي الـseed نشطين وفي فروعهم.<br>- يرجّع الكميات لقيم الـseed.<br>ما يلمس الأدمن ولا الفروع ولا كلمات المرور. ويستخدم أمر `flask --app wsgi demo-reset` داخل حاوية الـbackoffice |
| `powershell -ExecutionPolicy Bypass -File .\scripts\demo-stop.ps1` | يوقف Ollama، ثم `docker compose down` (بدون `-v`، فالبيانات تبقى). `-KeepServices` يوقف Ollama بس |

**ليش `-ExecutionPolicy Bypass`؟** Windows يمنع تشغيل ملفات `.ps1` افتراضياً. هذا الخيار يسمح بها لهذا الأمر بس، بدون ما يغيّر إعدادات الجهاز.

## تعديل الشرائح

- **التعديلات الصغيرة** (كلمة، رقم): سوّوها مباشرة في PowerPoint.
- **إعادة البناء من السكربت:** تمسح أي تعديل يدوي. الأوامر:

```powershell
cd docs\presentation\src
```

```powershell
npm install
```

```powershell
node build_deck.js
```

**ملاحظة عن النص العربي:** السكربت يقسم كل نص عربي إلى مقاطع: كل كلمة إنجليزية أو رقم في مقطع خاص بلغة `en-US`. بدون هذا، PowerPoint يقلب ترتيب الحروف والأرقام داخل النص العربي، مثلاً `qwen3:8b` تصير `b3:8qwen`.
