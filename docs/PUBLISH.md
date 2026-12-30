# انشر الأداة على لينك عام مجاني

النسخة دي مش محتاجة Claude. أي حد يفتح اللينك يقدر يحلل عميل. كل الخدمات هنا فيها خطة مجانية من غير كارت.

| الخدمة | بتعمل إيه | لازم؟ |
|---|---|---|
| Streamlit Community Cloud | بيشغّل الأداة ويديك اللينك | آه |
| Gemini API (من غير تفعيل الدفع) | بيفهم العميل ويحلل الإعلانات | آه |
| Tavily | بحث الويب عن المنافسين، 1000 بحث في الشهر | لأ، بس من غيره المنافسين أقل |
| Neon | بيحفظ النتايج لو الاستضافة عملت إعادة تشغيل | لأ، بس من غيره النتايج بتضيع |

## الخطوات
1. **Gemini:** افتح https://aistudio.google.com/apikey ودوس Create API key وانسخه. ماتفعّلش الدفع (Billing).
2. **Tavily:** افتح https://app.tavily.com واعمل حساب وانسخ الـ API key.
3. **Neon:** افتح https://console.neon.tech واعمل Project، ودوس Connect وانسخ الـ connection string اللي بيبدأ بـ `postgresql://`.
4. **Streamlit:** افتح اللينك ده وادخل بحساب GitHub اللي عليه الريبو:
   https://share.streamlit.io/deploy?repository=dayrify-prog/Dayra&branch=main&mainModule=public/streamlit_app.py
5. دوس **Advanced settings**، اختار Python 3.13، وفي خانة Secrets حط:
   ```toml
   GEMINI_API_KEY = "المفتاح"
   TAVILY_API_KEY = "المفتاح"
   DATABASE_URL = "postgresql://..."
   ```
6. دوس **Deploy**. أول مرة بتاخد كام دقيقة، وبعدها اللينك شغال.

المفاتيح مكانها خانة Secrets بس. ماتتكتبش في الريبو ولا في أي محادثة.

## الحدود
- شغلانة واحدة في المرة، والباقي في الدور. أقصى حاجة 20 تشغيلة في اليوم لكل الناس (غيّرها بـ `JOBS_A_DAY` في Secrets).
- لو Google وقف الطلبات من السيرفر، الأداة بتقف وتقولك، و"كمّل" بيبدأ من المنافس اللي وقفت عنده.
- لما حصة Gemini المجانية تخلص، اللي اتعمل بيتحفظ وتكمّل بكرة. الحصة الحقيقية مكتوبة في AI Studio تحت Rate limits.
- لو محدش فتح اللينك 12 ساعة، Streamlit بينيّمه. اللي يفتحه بعدها بيدوس زرار يصحّيه.
- كل نتيجة ليها لينك سري. اللي معاه اللينك يشوفها ويعدّل فيها. بتتحفظ آخر 150 نتيجة.
- Google بيستخدم اللي بيتبعت لـ Gemini المجاني في تحسين منتجاته، فماتحطش بيانات سرية. وشروطه بتمنع تقديم النسخة المجانية لمستخدمين في الاتحاد الأوروبي وبريطانيا وسويسرا.
- Meta وTikTok: الإعلانات بتتلزق بإيدك (نص الصفحة، صور، أو لينكات). الأداة مابتسحبش منهم.

## For developers
`public/streamlit_app.py` is a thin shell: it shows `adintel/web` in a component and passes each call to `adintel/host.py`. A single worker thread runs `python -m adintel auto` for one result at a time, with its own `ADINTEL_DATA` folder. `adintel/free.py` does the thinking through Gemini, and every answer goes through the checks in `adintel/brain.py`.

Run it here: `pip install -r public/requirements.txt`, set the keys as environment variables, then `streamlit run public/streamlit_app.py`.
