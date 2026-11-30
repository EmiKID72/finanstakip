# FinansTakip — Kişisel Finans ve Harcama Takip Web Uygulaması

**Sivas Bilim ve Teknoloji Üniversitesi**  
**Ders:** CENG 371 - Software Engineering (Dönem Projesi)  
**Öğrenci:** Emir Kıdır (230201056)  
**Öğretim Üyesi:** Prof. Dr. Metin Zontul  

---

## 1. Proje Özeti
**FinansTakip**, bireylerin nakit cüzdanlarını, banka hesaplarını, kredi kartlarını ve birikimlerini tek bir merkezi platformdan yönetmelerini, gelir ve giderlerini kategorize etmelerini, aylık bütçe limitleri belirleyerek limit aşımı uyarıları almalarını ve interaktif grafiklerle (Pasta, Çubuk ve Çizgi grafikleri) finansal sağlıklarını analiz etmelerini sağlayan tam kapsamlı, Türkçe bir web uygulamasıdır.

## 2. İlişkisel Veritabanı Şeması (5 Tablo - Bireysel Proje Gereksinimi)
Proje Proposal dokümanındaki (Bölüm 3 - Şekil 1 ve Tablo 2) ilişkisel veritabanı tasarımına birebir uygun olarak **5 normalize ilişkisel tablo** içerir:

| # | Tablo Adı (`db_table`) | Birincil Anahtar (PK) | Yabancı Anahtarlar (FK) | Sütunlar ve Görevi |
|---|---|---|---|---|
| 1 | **`Users`** | `UserID` | - | `FullName`, `Email`, `PasswordHash` (PBKDF2-SHA256), `CreatedAt` |
| 2 | **`Accounts`** | `AccountID` | `UserID` → `Users(UserID)` | `AccountName`, `AccountType`, `InitialBalance`, `CurrentBalance`, `Currency`, `Color`, `Icon` |
| 3 | **`Categories`** | `CategoryID` | `UserID` → `Users(UserID)` | `CategoryName`, `Type` (`Income`/`Expense`), `Color`, `Icon` |
| 4 | **`Transactions`** | `TransactionID` | `UserID` → `Users`, `AccountID` → `Accounts`, `CategoryID` → `Categories` | `Amount`, `TransactionDate`, `Note`, `CreatedAt` |
| 5 | **`Budgets`** | `BudgetID` | `UserID` → `Users(UserID)`, `CategoryID` → `Categories(CategoryID)` | `MonthlyLimit`, `Month`, `Year` |

---

## 3. Yerel Bilgisayarda Çalıştırma

Proje klasöründe (`software`) terminali açıp aşağıdaki komutları çalıştırın:

```powershell
python manage.py makemigrations finance
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Tarayıcınızdan **`http://127.0.0.1:8000`** adresine gidin.

### Hazır Demo Hesabı Bilgileri
Ana sayfadaki veya giriş ekranındaki **"Tek Tıkla Canlı Demo Hesabına Gir"** butonuna tıklayabilir ya da aşağıdaki bilgilerle giriş yapabilirsiniz:
- **E-posta:** `emir@sbtu.edu.tr`
- **Şifre:** `demo1234`

---

## 4. Canlıya Alma (Render.com / Railway / PythonAnywhere)

Projede canlıya alma için gerekli tüm yapılandırma dosyaları (`requirements.txt`, `Procfile`, `render.yaml`, `build.sh`) hazırdır:

1. Bu klasörü bir GitHub deposuna (repository) yükleyin.
2. **Render.com** üzerinde **New -> Web Service** (veya **Blueprint**) seçip GitHub deponuzu bağlayın.
3. Render otomatik olarak `render.yaml` / `build.sh` dosyasını okuyarak veritabanı tablolarını oluşturacak, örnek verileri yükleyecek ve canlı bir `https://finanstakip-ceng371.onrender.com` alan adı üzerinden uygulamayı yayınlayacaktır.
4. İsteğe bağlı olarak `DATABASE_URL` ortam değişkenine PostgreSQL veya MySQL bağlantı adresi tanımlandığında sistem otomatik olarak o veritabanına bağlanır.
