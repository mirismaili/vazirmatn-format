# Vazirmatn Format

نسخه‌ای توسعه‌یافته از فونت متغیر **وزیرمتن (`v33.003`)** با قابلیت **فرمت‌دهی خودکار و داخلی (Built-in) در سطح فونت** برای اعداد ریاضی، ممیز و کامای فارسی، شماره تلفن، شماره کارت ۱۶ رقمی و شماره IBAN ۲۴ رقمی؛ بدون تغییر در متن واقعی (`input.value` یا هنگام copy/paste).

- **[پیش‌نمایش زنده و تست آنلاین (GitHub Pages)](https://mirismaili.github.io/vazirmatn-format/)**
- **[دانلود فایل‌های فونت از بخش Releases](https://github.com/mirismaili/vazirmatn-format/releases)**

---

> درود خدا به روان پاک زنده یاد **صابر راستی‌کردار** 🖤
>
> بزرگ‌مردی که بی‌چشم‌داشت، خط پارسی را در عصر رایانه و ارتباطات، زنده نگه داشت‌؛ در روزگاری که هوش مصنوعی، مانند امروز، دستیار و کمک‌حالش نبود…
>
> تا امروز من در نبودش (بدون داشتن دانش و مهارت کافی) بتوانم چند قابلیت کاربردی و مفید، با کمک هوش مصنوعی، به آن بیافزایم. 🖤

---

## ویژگی‌های OpenType

تمام ویژگی‌ها به‌صورت **اختیاری (Opt-in)** در قالب Stylistic Sets (`ss01` تا `ss06`) و یک محور متغیر سفارشی (`GAPW`) پیاده‌سازی شده‌اند تا حالت پیش‌فرض فونت کاملاً دست‌نخورده باقی بماند:

| ویژگی       | نام در فونت               | کاربرد                                                                                                                                                                                       |
| :---------- | :------------------------ | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ss01`      | Farsi Digits              | فارسی‌سازی ارقام + تبدیل **متنی و هوشمند** `.` به `٫` و `,` به `٬` فقط در کانتکست اعداد (نقطه جمله، نام فایل و آی‌پی دست‌نخورده می‌مانند)                                                    |
| `ss02`      | Thousands Separator       | جداکننده هزارگان خودکار برای اعداد صحیح تا ۳۹ رقم (با محافظت تا ۲۴ رقم اعشار)                                                                                                                |
| `ss03`      | Farsi Numeric Punctuation | تبدیل **بدون شرط** همه‌ی `.` به `٫` و همه‌ی `,` به `٬` (مناسب فیلدهای عددی خالص)                                                                                                             |
| `ss04`      | Phone Number              | فاصله‌گذاری خودکار با `GPOS` برای شماره‌های با شروع `09`/`۰۹` (۵ تا ۱۱ رقم ← `0912 345 67 89`) و `+98`/`+۹۸` (۳ تا ۱۲ رقم بعد از `+` ← `+98 123 456 78 90`)؛ طول بیشتر از سقف مجاز بدون فرمت |
| `ss05`      | Card Number               | فاصله‌گذاری خودکار با `GPOS` برای شماره‌های ۵ تا ۱۶ رقم (۴-۴-۴-۴ ← `1234 5678 9012 3456`)؛ از ۱۷ رقم به بالا بدون فرمت                                                                       |
| `ss06`      | IBAN Number               | فاصله‌گذاری خودکار با `GPOS` برای ۳ تا ۲۴ رقم (۲-۴-۴-۴-۴-۴-۲ ← `12 3456 7890 1234 5678 9012 34`) با یا بدون پیشوند `IR`/`ir`؛ از ۲۵ رقم به بالا بدون فرمت                                    |
| `tnum`      | Tabular Figures           | ارقام هم‌عرض (قابل ترکیب با تمام ویژگی‌های بالا)                                                                                                                                             |
| محور `GAPW` | Group Gap                 | محور متغیر برای تنظیم پیوسته عرض فاصله‌ی بین گروه‌ها در `ss04`، `ss05` و `ss06` از `0` تا `1200` (پیش‌فرض: `550`)                                                                            |

> [!NOTE]
> هر دو نسخه **معمولی (`Vazirmatn Format`)** و **نقطه‌گرد (`Vazirmatn RD Format`)** در فرمت‌های `WOFF2`، `WOFF` و `TTF` ساخته می‌شوند و تمام ویژگی‌ها روی ارقام انگلیسی، فارسی و عربی (و همچنین هنگام ویرایش زنده در `<input>` کروم با زنجیره‌ی `UNSAFE_TO_BREAK`) تست شده‌اند.

---

## راهنمای تنظیمات CSS

### ۱. بارگذاری فونت (`@font-face`)

```css
@font-face {
  font-family: "Vazirmatn Format";
  src:
    url("Vazirmatn-Format[wght].woff2") format("woff2"),
    url("Vazirmatn-Format[wght].woff") format("woff"),
    url("Vazirmatn-Format[wght].ttf") format("truetype");
  font-weight: 100 900;
  font-style: normal;
  font-display: swap;
}

/* در صورت نیاز به نسخه نقطه‌گرد: */
@font-face {
  font-family: "Vazirmatn RD Format";
  src:
    url("Vazirmatn-RD-Format[wght].woff2") format("woff2"),
    url("Vazirmatn-RD-Format[wght].woff") format("woff"),
    url("Vazirmatn-RD-Format[wght].ttf") format("truetype");
  font-weight: 100 900;
  font-style: normal;
  font-display: swap;
}
```

### ۲. فعال‌سازی ویژگی‌ها در فیلدهای مختلف

```css
/* عدد ریاضی با ارقام فارسی، جداکننده هزارگان و تبدیل بی‌قید ممیز و کاما */
.number-field {
  font-family: "Vazirmatn Format", sans-serif;
  font-feature-settings:
    "ss01" 1,
    "ss02" 1,
    "ss03" 1;
}

/* شماره تلفن (09... یا +98...) */
.phone-field {
  font-family: "Vazirmatn Format", sans-serif;
  font-feature-settings:
    "ss01" 1,
    "ss04" 1;
}

/* شماره کارت ۱۶ رقمی */
.card-field {
  font-family: "Vazirmatn Format", sans-serif;
  font-feature-settings:
    "ss01" 1,
    "ss05" 1;
}

/* شماره IBAN ۲۴ رقمی (با یا بدون IR) */
.iban-field {
  font-family: "Vazirmatn Format", sans-serif;
  font-feature-settings:
    "ss01" 1,
    "ss06" 1;
}
```

### ۳. ارقام هم‌عرض (`tnum`) و تنظیم فاصله‌ی گروه‌ها (`GAPW`)

برای جدول‌ها یا هم‌ترازی عمودی می‌توانید `tnum` را به هر کدام اضافه کنید، و با محور متغیر `GAPW` عرض فاصله‌ی بین گروه‌های ارقام را تغییر دهید (هنگام استفاده از `font-variation-settings` مقدار `wght` را هم همراه آن بنویسید):

```css
.tabular-card {
  font-family: "Vazirmatn Format", sans-serif;
  font-feature-settings:
    "ss01" 1,
    "ss05" 1,
    "tnum" 1;
  font-variation-settings:
    "wght" 500,
    "GAPW" 450;
}
```

> [!TIP]
> اگر شماره تلفن با پیشوند `+98` را داخل یک جمله راست‌به‌چپ (RTL) قرار می‌دهید، روی عنصر شماره ویژگی `dir="ltr"` بگذارید تا الگوریتم Bidi علامت `+` را از ابتدای `98` جدا نکند. ضمناً ویژگی `ss02` (جداکننده هزارگان) را هم‌زمان با `ss04`/`ss05`/`ss06` فعال نکنید.

---

## ساخت و تست محلی

فایل‌های فونت خروجی در پوشه‌ی `dist/` ساخته می‌شوند (این پوشه در `.gitignore` قرار دارد و فایل‌های آماده در [Releases](https://github.com/mirismaili/vazirmatn-format/releases) منتشر می‌شوند):

```bash
pip install -r requirements.txt
python build.py
python verify.py
```

---

## مجوز و قدردانی

- این پروژه بر پایه‌ی فونت متن‌باز **[وزیرمتن (`v33.003`)](https://github.com/rastikerdar/vazirmatn)** اثر زنده یاد **صابر راستی‌کردار** ساخته شده و مطابق شرایط [SIL Open Font License 1.1](LICENSE) منتشر می‌شود.
- با سپاس از **Tristan Hume** و مخزن **[`trishume/numderline`](https://github.com/trishume/numderline)** برای ایده‌پردازی و پژوهش‌های الهام‌بخش در زمینه فرمت‌دهی خودکار اعداد با قوانین OpenType که الهام‌بخش پیاده‌سازی این پروژه بود.
