<div dir="rtl">

# سمارت كور ستوديو — وكيل مساحة العمل

### حوّل أي نموذج شات على الويب لوكيل محلي بيشتغل على جهازك

> Read the [English guide](README.md).

## تنزيل Studio لويندوز

**[نزّل مثبّت SmartCore Studio لويندوز x64](https://github.com/aaserag1/SmartCore-Studio-Workspace-Agent/releases/latest/download/SmartCore-Studio-Setup-x64.exe)** · [ملاحظات الإصدار وبصمة SHA-256](https://github.com/aaserag1/SmartCore-Studio-Workspace-Agent/releases/latest)

شغّل المثبّت وافتح **SmartCore Studio** من قائمة Start. لو بتحدّث تثبيت موجود، اقفل Studio من قائمة الأيقونة في منطقة الإشعارات وشغّل المثبّت على نفس مسار التثبيت. Studio بيحتفظ بالمحادثات والإعدادات في مجلد بيانات المستخدم. المثبّت بيضم تطبيق الديسكتوب والخادم المحلي وملفات إضافة المتصفح.

**الجديد في v2.0.2**

- باك إند مقسم إلى وحدات ووكلاء متكاملون محصّنون ضد SSRF: فصل `chat_store.py` و`chat_targets.py` و`agent_loop.py` و`bridge_diagnostics.py` و`bridge_transports.py`؛ مع تركيب أدوات البحث على الويب (`web_fetch` و`browser_open`) مع وكلاء مساحة العمل والكمبيوتر والمهارات وMCP داخل جلسات Playwright معزولة وحماية تثبيت IP ضد DNS rebinding.
- تقسيم حزمة واجهة Vite وتحديث ذكي واعٍ بحالة التبويب: تحميل كسول للشاشات، توحيد `Modal` و`useEscapeLayer` بترتيب LIFO، فصل خطافات الواجهة والدردشة (`components/layout/` و`components/chat/`)، وتقليص الحزمة الرئيسية لما دون `100 kB`.
- تشخيصات جسر الويب وتغطية CI كاملة: إضافة `error_selectors` للمحولات ووسوم `[diag: ...]` معقّمة، واختبارات Streamable HTTP لـ MCP، واختبارات واجهة (`Vitest`) واختبارات إضافة المتصفح (`node:test`) وتشغيل فحوصات Playwright Chromium في CI بدون أي تخطٍ.

لو حمّلت الإضافة من فولدر، اعمل إعادة تحميل لـSmartCore Companion من صفحة الإضافات بعد تحديث ملفاتها، وبعدها حدّث تبويب الشات المربوط.

**الفكرة الأساسية:** عندك نماذج شات قوية مفتوحة في المتصفح أصلاً — Gemini وChatGPT وClaude وDeepSeek. لوحدها هي محبوسة جوه التبويب: أقصى حاجة تعملها ترفعلها ملف وتستنى الرد وتنسخه بنفسك. **SmartCore Studio بيكسر الحيطة دي.** إضافة متصفح بتوصل تبويب الشات اللي انت مسجل دخولك فيه أصلاً، عبر WebSocket محلي، بهارنس شغال على جهازك — والنموذج العادي بيتحول لـ **وكيل مساحة عمل**: بيشوف فولدر مشروعك، بيقرأ ملفاتك ويبحث فيها، بيقترح تعديلات، وبينفذ إجراءات على جهازك، وكل كتابة أو أمر بيستنى موافقتك الصريحة الأول.

مش محتاج مفتاح API للنموذج المربوط — بيستخدم جلسة الويب اللي انت فاتحها أصلاً.

## قبل / بعد

| | نموذج الشات لوحده في المتصفح | نفس النموذج + SmartCore Studio |
| --- | --- | --- |
| ملفاتك | مش شايفها — بترفع ملف واحد كل مرة | بيشوف شجرة مساحة العمل، وبيعدد ويبحث ويقرأ الملفات بنفسه |
| تعديل الكود | بيديك نص تنسخه وتلصقه | بيقترح `edit_file` / `write_file` مع Diff بتوافق عليه |
| تشغيل حاجة | مستحيل | بيقترح أوامر شل؛ بتتنفذ بعد موافقتك بس |
| جهازك | مفيش وصول خالص | وكيل كمبيوتر: معلومات نظام، عمليات، لقطة شاشة، فتح تطبيقات، ماوس وكيبورد — كله بموافقة |
| السياق | اللي بتلصقه بس | حلقة الوكيل بترجع نتائج الأدوات للنموذج خطوة خطوة (لحد 12 خطوة في الدور) |

## إزاي الجسر بيشتغل

1. بتفتح موقع شات مدعوم في Chrome/Edge وتسجل دخولك عادي.
2. إضافة **SmartCore Studio Companion & Web Bridge** (Manifest V3، فولدر `extension/`) بتربط التبويب ده وبتتصل بباك إند Studio المحلي عبر WebSocket: `ws://127.0.0.1:4010/api/bridge/ws`، محمي بـ **توكن ربط** محلي بتنسخه من Studio وتحطه في اللوحة الجانبية للإضافة.
3. التبويب بيظهر جوه Studio كنموذج — `bridge/gemini` و`bridge/chatgpt` و`bridge/claude` و`bridge/deepseek`… — تقدر تختاره في أي مكان بيستخدم نموذج، بما فيه وكيل مساحة العمل ووكيل الكمبيوتر.
4. لما الوكيل يحتاج النموذج، Studio بيبعت البرومبت عبر الـ WebSocket؛ الإضافة بتكتبه في تبويب الشات الحقيقي، وبترجع الرد متدفق حتة حتة، والهارنس بيقرأ توجيهات الأدوات من النموذج (JSON صارم) وبينفذها محلياً: أدوات القراءة بتشتغل فوراً جوه الفولدر اللي اخترته؛ والتعديلات والأوامر بتقف في **قائمة الموافقة البشرية**.
5. نتائج الأدوات بترجع للنموذج عبر نفس الجسر، فالنموذج بيكمل شغل بحالة حقيقية وحديثة من جهازك لحد ما المهمة تخلص.

**محولات مواقع جاهزة:** Gemini (`gemini.google.com`) وChatGPT (`chatgpt.com`) وClaude (`claude.ai`) وDeepSeek (`chat.deepseek.com`) وQwen Chat وHuggingChat، بالإضافة لمحول عام لواجهات شات تانية — والمحولات قابلة للتعديل، فمواقع جديدة ممكن تتضاف بـ selectors. وفيه كمان جلسة Playwright ثابتة كوسيلة نقل بديلة. والإضافة فيها كمان رفيق ذكاء اصطناعي في لوحة جانبية لأي صفحة ويب.

الجسر بيعتمد على واجهة موقع الشات وجلسة تسجيل دخولك وحدود استخدام الموقع. أكمل تسجيل الدخول أو فحص CAPTCHA في التبويب. اتصال Studio بالإضافة محلي، وموقع الشات اللي اخترته بيستقبل الرسائل ومقتطفات الملفات ونتائج الأدوات والصور اللي بتتبعت عبر الجسر.

## المعمارية

```mermaid
flowchart TD
    subgraph Browser["متصفحك (مسجل دخولك)"]
        Chat["نموذج شات ويب<br/>Gemini / ChatGPT / Claude / DeepSeek / Qwen"]
        Ext["إضافة SmartCore<br/>extension/ — MV3 + content script"]
        Chat <-->|"بتكتب البرومبت وبترجع الرد"| Ext
    end

    subgraph Local["جهازك (loopback بس)"]
        Studio["باك إند Studio<br/>scripts/studio_api.py — FastAPI :4010"]
        Bridge["جسر شات الويب<br/>scripts/web_bridge.py"]
        Agent["وكيلا مساحة العمل والكمبيوتر<br/>scripts/workspace_agent.py, computer_agent.py"]
        Approval["قائمة الموافقة البشرية<br/>التعديلات والأوامر بتقف هنا"]
        Files[("فولدر مساحة عملك<br/>+ إجراءات نظام التشغيل")]
        Gateway["بوابة LLM (اختيارية)<br/>LiteLLM, config.yaml :4000"]
        UI["واجهة Studio<br/>app/ React"]
    end

    Ext <-->|"WebSocket /api/bridge/ws<br/>توكن الربط"| Bridge
    Bridge --- Studio
    Studio --> Agent
    Agent -->|"أدوات قراءة وبحث"| Files
    Agent -->|"مقترحات كتابة وتعديل وتشغيل"| Approval
    Approval -->|"بعد موافقتك بس"| Files
    UI --> Studio
    Studio --> Gateway
    Gateway -->|"مفاتيح API بتاعتك لو ظبطتها"| Providers["واجهات Gemini / DeepSeek / Groq / OpenRouter"]
```

## مميزات داعمة

**Studio (واجهة الويب)**

- واجهة ثنائية اللغة: عربي RTL / إنجليزي LTR (React + TypeScript، بناء Vite).
- دردشة متعددة النماذج (نماذج API ونماذج ويب مربوطة جنب بعض)، خزنة مفاتيح محلية، لوحة تحكم برسوم موثوقية، استوديو صور وفيديو (بمفتاحك).
- استخدم **Skills** لتشغيل خطوات قابلة لإعادة الاستخدام. تقدر تضيف مهارة للمشروع في `.smartcore/skills/<name>/SKILL.md` داخل المجلد المربوط.
- اربط خوادم **MCP** من **التكاملات والفحص** عبر stdio محلي أو HTTP/SSE. Studio بيطلب موافقتك عند تشغيل أداة تتطلبها.

**وكيلا مساحة العمل والكمبيوتر**

- مستكشف معزول لفولدر بتختاره؛ المسارات الحساسة (`.env` و`.ssh` و`.git`…) مستبعدة.
- قائمة موافقة لكل كتابة ملف وأمر شل/نظام — مفيش حاجة بتتنفذ في صمت.
- بعد الموافقة على أمر طرفية، Studio بيرجّع كود الخروج و`stdout` و`stderr` تلقائيًا لنفس المحادثة.
- لقطات الشاشة بتتبعت كصور مع نماذج الرؤية ومواقع الشات المتوافقة مع الجسر.
- وكيل متصفح Playwright (`/web`) ووكيل استخدام كمبيوتر (`/pc`) ورا نفس نموذج الموافقة.

**بوابة LLM (اختيارية، لنماذج API)**
- نقطة محلية متوافقة مع OpenAI (`http://127.0.0.1:4000/v1`) فوق LiteLLM: مجموعات نماذج بانتقال احتياطي (Gemini ← DeepSeek افتراضياً)، موازنة حمل على مفاتيح متعددة، إعادة محاولة وتهدئة، إعدادات جاهزة (`default` و`free-tier` و`coding`)، مصادقة بمفتاح رئيسي، أدوات `--init` / `--doctor` / `--stats`. شوف قسم الإعدادات تحت.

كل حاجة مربوطة بـ loopback (`127.0.0.1`) افتراضياً. SmartCore بيحسن الاعتمادية، بس ما يقدرش يضمن التوفر: ده معتمد على شبكتك وحسابات المزودين والحصص والنماذج اللي ظبطتها.

## SmartCore Free

اختار **محلي داخل Studio · Qwen3 1.7B** لتشغيل المحادثة على جهازك. من لوحة النموذج تقدر تستورد الملف الموجود بعد التحقق من بصمته أو تنزّله. إصدارات ويندوز x64 اللي فيها المحرّك المضمّن بتحمّل النموذج عند أول طلب، وSmartCore Free يقدر يستخدمه كبديل محلي.

لبناء نسخة ويندوز، شغّل `scripts/package-local-inference.ps1` وأضف مجلد المحرّك الناتج باسم `local-inference` بجانب `smartcore-backend.exe`. ملفات النموذج بتتخزن في مجلد بيانات Studio.

اختار **SmartCore Free** من قائمة النماذج في الشات. أضف مفتاح OpenRouter في خزنة المفاتيح أو شغّل Ollama بنموذج محادثة مثبّت محليًا على `127.0.0.1:11434`. الشات بيشتغل حتى لو البوابة مقفولة. للربط ببرنامج تاني استخدم المعرّف `smartcore-free` والمفتاح الرئيسي المحلي مع `/v1/chat/completions` في Studio أو البوابة المدمجة. المعرّف ده مستقل عن إعدادات LiteLLM المنفصلة.

- المحرك بيرتّب النماذج حسب نوع المهمة والقدرات والسرعة ونجاح الردود وتقييماتك المحلية. تحليل الصور يحتاج نموذج بيدعم الصور. تقدر تغيّر تقييمك أو تلغيه، وبيأثر على ترتيب المهام المشابهة.
- لو فيه مفتاح OpenRouter، سياق المحادثة ممكن يتبعت للنماذج المجانية هناك أولًا. المحرك بيستخدم المفتاح الرئيسي للمزوّد، وبيراجع [الكتالوج المجاني](https://openrouter.ai/docs/guides/routing/routers/free-router) كل خمس دقايق أثناء الاستخدام، وبيحط سقف صفر لسعر الإدخال والإخراج والطلب. الشريط بيعرض [الحصة اليومية](https://openrouter.ai/docs/api/reference/limits) لما تكون متاحة. حالة التوفر مبنية على الكتالوج وفترة الانتظار من غير إرسال طلب تجريبي لكل نموذج.
- قبل أول جزء من الرد، الشات العادي ممكن يجرّب لحد ٣ مسارات على OpenRouter ومسارين محليين. عند تقييد الحساب، المحرك بيوقف المحاولات الخارجية مؤقتًا. لو الرد بدأ مش بيعيد الطلب. المحرك ما بينزّلش نماذج، وما بيحوّلش لمدفوع، وما بيولّدش صور. الأدوات الخارجية ممكن يكون ليها تكلفة مستقلة.
- **مجلس النماذج** بيحتاج موافقة لكل رسالة في شات بدون أدوات. بيشارك سياق المحادثة والمسودات بين ٣ نماذج متاحة على الأقل، في ٤ طلبات للتحليل والصياغة والمراجعة وتجميع الإجابة. بيتوقف عند حدوث خطأ، ومش بينفّذ أوامر.
- في شات SmartCore Free من غير مشروع أو أدوات، افتح **نماذج مجانية فقط** لتفعيل Kilo أو AI Horde للرسالة الحالية. المسارات العامة دي بتشتغل بدون مفاتيح حساب، والمحرك بيجرّبها بعد OpenRouter وقبل النموذج المحلي. المزود المختار ممكن يستقبل نص المحادثة. AI Horde بيعتمد على أجهزة متطوعين ووقت الرد ممكن يطول.

## البدء السريع

### 1. الاستنساخ والتثبيت

```bash
git clone https://github.com/aaserag1/SmartCore-Studio-Workspace-Agent.git
cd SmartCore-Studio-Workspace-Agent
python -m venv .venv
```

فعّل البيئة:

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux
source .venv/bin/activate
```

ثبّت الاعتمادية المثبتة الإصدار (Python 3.10+):

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 2. تهيئة `.env` والأسرار

```bash
python scripts/start_proxy.py --init
```

هذا ينشئ `.env` من `.env.example` ويولّد `LITELLM_MASTER_KEY` آمنًا. بعدها افتح `.env` وأضف بيانات المزوّدين (انظر [الإعدادات](#الإعدادات)). لا ترفع `.env` أو بيانات حقيقية إلى المستودع أبدًا.

### 3. التحقق والتشخيص وتشغيل البوابة

```bash
python scripts/start_proxy.py --check-only
python scripts/start_proxy.py --doctor
python scripts/start_proxy.py
```

لو عندك مفتاح مزوّد واحد فقط حاليًا، شغّل بوضع المزوّد الجزئي:

```bash
python scripts/start_proxy.py --allow-partial-providers
```

اختصارات المنصات: `.\Run_LiteLLM.bat` أو `.\run.ps1` على ويندوز، و`./run.sh` على macOS/Linux. نقطة الاتصال الافتراضية هي `http://127.0.0.1:4000/v1`.

### 4. تشغيل SmartCore Studio

```bash
# Build the React UI
cd app
npm install
npm run build

# Run in your browser via the Studio backend
cd ..
python scripts/studio_api.py --open
```

### 4.5. اربط محادثة من المتصفح

1. افتح **جسر الشات والإضافة** في Studio وافتح مجلد الإضافة المرفق. لو بتشغّل من الكود المصدري، استخدم مجلد `extension/`.
2. افتح صفحة الإضافات في Chrome أو Edge، وفعّل **Developer mode**، واختر **Load unpacked** وحدّد مجلد الإضافة.
3. افتح اللوحة الجانبية لإضافة SmartCore، وانسخ إليها **رابط Studio** و**توكن الربط المحلي** من Studio، ثم اضغط **حفظ والاتصال**.
4. افتح محادثة مسجّل الدخول إليها زي Gemini، واربط التبويب من اللوحة الجانبية، ثم اختاره كنموذج في شات Studio.

### 5. ربط عميل API

| الإعداد | القيمة |
| --- | --- |
| Base URL | `http://127.0.0.1:4000/v1` |
| API key | قيمة `LITELLM_MASTER_KEY` |
| Model | `smart-core` (سريع) أو `smart-reasoning` (تفكير أعمق) |

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://127.0.0.1:4000/v1",
    api_key="YOUR_LITELLM_MASTER_KEY",
)
resp = client.chat.completions.create(
    model="smart-core",
    messages=[{"role": "user", "content": "Hello!"}],
)
print(resp.choices[0].message.content)
```

### الإعدادات الجاهزة والإحصائيات والتشخيص

```bash
python scripts/presets.py --list
python scripts/start_proxy.py --preset free-tier --check-only
python scripts/start_proxy.py --init --preset coding

python scripts/start_proxy.py --stats
python scripts/stats.py --hours 24 --json
python scripts/doctor.py --offline --allow-partial-providers
```

### Docker Compose (البوابة فقط)

```bash
docker compose up -d
docker compose ps
docker compose logs -f smartcore
docker compose down
```

منفذ الحاوية منشور على `127.0.0.1` فقط افتراضيًا.

## الإعدادات

كل الأسرار تعيش في `.env` (المنشأ من `.env.example`)، و`config.yaml` يحتوي مراجع `os.environ/...` فقط.

| المتغير | مطلوب؟ | الغرض |
| --- | --- | --- |
| `GEMINI_API_KEY` | نعم (الإعداد الافتراضي) | مفتاح Google AI Studio للنماذج الأساسية |
| `DEEPSEEK_API_KEY` | نعم (الإعداد الافتراضي) | مفتاح DeepSeek للنماذج الاحتياطية |
| `GEMINI_API_KEYS` / `DEEPSEEK_API_KEYS` | لا | مجموعات مفاتيح مفصولة بفواصل لموازنة الحمل |
| `GROQ_API_KEY` | لا | نماذج Groq في إعدادي `free-tier` و`coding` |
| `OPENROUTER_API_KEY` | لا | نماذج OpenRouter المجانية في إعداد `free-tier` |
| `OPENAI_API_KEY` | لا | مزوّد اختياري / استوديو الصور والفيديو |
| `FAL_KEY` | لا | مزوّد وسائط اختياري لاستوديو الصور والفيديو |
| `LITELLM_MASTER_KEY` | نعم | مفتاح مصادقة البوابة (يُولَّد تلقائيًا بـ `--init` ويبدأ بـ `sk-`) |
| `HOST` / `PORT` | لا | عنوان الاستماع المحلي لـ `scripts/start_proxy.py` (افتراضيًا `127.0.0.1` / `4000`) |

لتخصيص التوجيه عدّل `config.yaml`: النشرات التي تشترك في `model_name` نفسه تكوّن مجموعة متوازنة الحمل، و`router_settings.fallbacks` و`context_window_fallbacks` يحددان سلاسل الاحتياطي. تحقق بعد كل تغيير:

```bash
python scripts/check_config.py config.yaml --check-versions
python scripts/check_config.py config.yaml --env-file .env --check-env
```

حالة التشغيل المحلية (الإعدادات والمحادثات والمقاييس وبيانات الوسائط وحالة الجسر ومساحة العمل) تعيش في `.smartcore/` ولا ينبغي رفعها للمستودع.

## بنية المشروع

```text
.
├── app/                  # Studio web UI (React + TypeScript + Vite, Arabic RTL / English LTR)
│   └── src/
│       ├── components/   # Dashboard, Chat, Key Vault, Browser, Computer Use, Media, …
│       │   ├── chat/     # Session hook, messages, history, approvals, routing and commands
│       │   ├── layout/   # Controller hook, sidebar navigation and command palette
│       │   └── mcp/      # Server editor, launch preview and tool controls
│       ├── api.ts        # HTTP API client for the Studio backend
│       └── i18n.ts       # Arabic/English strings
├── extension/            # Chrome/Edge MV3 side-panel companion + Web Chat Bridge
│   ├── bridge_content.js # Prompt submission and response streaming
│   └── page_companion.js # Page context and floating assistant
├── scripts/              # Python backend and tooling
│   ├── start_proxy.py    # Gateway launcher (--init / --doctor / --stats / --preset)
│   ├── studio_api.py     # Studio backend (FastAPI app composition)
│   ├── studio_*_routes.py# Focused route modules (chat, workspace, browser, media, …)
│   ├── workspace_agent.py    # Workspace chat loop
│   ├── workspace_files.py    # Path checks, tree, search, reads and diff previews
│   ├── workspace_actions.py  # Folder history and approval queue for edits and commands
│   ├── browser_agent.py      # AI browser task loop
│   ├── browser_session.py    # Playwright sessions and page operations
│   ├── browser_chat.py       # Persistent chat prompts, attachments and replies
│   ├── browser_paths.py      # Profile paths and URL validation
│   ├── mcp_client.py         # MCP server management and tool approvals
│   ├── mcp_config.py         # Configuration and trusted launch definitions
│   ├── mcp_connection.py     # Local and remote MCP sessions
│   ├── mcp_tools.py          # Tool schemas and output formatting
│   ├── computer_agent.py     # Computer chat loop
│   ├── computer_actions.py   # Approval, persistence and cancellation
│   ├── computer_commands.py  # Terminal and application launcher
│   ├── computer_desktop.py   # Screenshots, mouse and keyboard
│   ├── computer_paths.py     # OS path checks
│   ├── computer_system.py    # System info, processes and directory listings
│   ├── chat_engine.py    # Multi-provider chat streaming orchestrator
│   ├── chat_store.py     # SQLite conversation history and metadata persistence
│   ├── chat_targets.py   # Model target resolution and catalog discovery
│   ├── agent_loop.py     # Shared composable agent loop and browser research step
│   ├── web_bridge.py         # Extension and Playwright chat sessions
│   ├── bridge_adapters.py    # Website selectors and sign-in detection
│   ├── bridge_config.py      # Pairing and bridge settings
│   ├── bridge_diagnostics.py # Bounded diagnostic sanitization and formatting
│   ├── bridge_prompt.py      # Conversation context and screenshots
│   ├── bridge_transports.py  # WebSocket extension, Playwright and webhook transports
│   ├── media_studio.py   # Image/Video Studio (BYOK)
│   ├── presets.py        # Routing presets (default / free-tier / coding)
│   ├── check_config.py   # Config validation
│   ├── doctor.py         # Diagnostics
│   └── stats.py          # Local usage statistics
├── tests/                # Backend test suite (unittest)
├── docs/architecture.md  # Maintained architecture notes
├── config.yaml           # Gateway model deployments + fallback routing
├── docker-compose.yml    # Gateway container (loopback-published)
├── .env.example          # Environment template (no real secrets)
├── run.sh / run.ps1 / Run_LiteLLM.bat
└── requirements.txt      # Pinned LiteLLM proxy dependency
```

## التطوير

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
python scripts/check_config.py config.yaml --check-versions
cd app && npm test && npm run build
cd .. && node --test tests/test_extension_js.mjs
python tests/check_chat_ui.py
```

## ملاحظات أمان

- احتفظ بالمضيف الافتراضي `127.0.0.1` إلا لو أضفت عمدًا TLS وقواعد جدار ناري وضوابط وصول مناسبة.
- لا تستخدم مفتاح مزوّد مكان `LITELLM_MASTER_KEY`، ودوّر أي مفتاح طُبع أو رُفع أو شُورك بالخطأ.
- عامل رموز اقتران جسر المتصفح كأسرار، وأبقِ الموافقة البشرية مفعلة لكتابة مساحة العمل وإجراءات الكمبيوتر والطرفية.
- اقرأ [SECURITY.md](SECURITY.md) قبل الإبلاغ عن ثغرة.

## الترخيص

منشور تحت [رخصة MIT](LICENSE).

من إنشاء أحمد عادل (أبو عادل) ومفتوح لمساهمات المجتمع.

</div>
