# CoreBase ERP — Tam Baş Plan (Master Plan: 2026–2030+)

> **Sənədin Məqsədi:** CoreBase v2-ni indiki erkən MVP vəziyyətindən **təhlükəsiz, riyazi/hüquqi cəhətdən qüsursuz, Azərbaycanın 2026–2030 rəqəmsal dövlət ekosisteminə tam inteqrasiyalı və regional bazarda 1C/Logo-nu əvəzləyən aparıcı modern ERP platformasına** çevirmək üçün vahid texniki, məhsul və biznes yol xəritəsi.  
> **Əsaslıq:** Bu plan `CoreBase-Solutions/CoreBase` repozitoriyasının sətir-sətir texniki auditinə ([corebase_erp_audit_report.md](file:///C:/Users/Lenovo/.gemini/antigravity/brain/d6ae2da2-a16e-4887-a22f-a9d300041fd5/corebase_erp_audit_report.md)) və 2026–2030 qanunvericilik/bazar araşdırmasına ([corebase_future_roadmap_2026_2030.md](file:///C:/Users/Lenovo/.gemini/antigravity/brain/d6ae2da2-a16e-4887-a22f-a9d300041fd5/corebase_future_roadmap_2026_2030.md)) əsaslanır.

---

## 1. Strateji Vizyon və Qızıl Arxitektura Qaydaları

### 1.1 Məhsul Mövqeyi (Positioning)
- **Kimi əvəzləyirik?** Köhnəlmiş, ağır, lokalizasiyası bahalı və UX-i zəif **1C**, **Logo** və mürəkkəb **Odoo** quraşdırmalarını.
- **Unikal Üstünlüyümüz (Moat):**
  1. **Azərbaycan-birinci (AZ-First) rəsmi uyğunluq:** e-Qaimə, ƏDV depozit, 2026–2028 vergi/əməkhaqqı, ƏMAS, E-Kassa, AYNA E-ƏNQ, CBAR Open Banking, SİMA İmza — hamısı "qutudan çıxan" hazır protokollarla.
  2. **Private Client Server + Fleet Control:** Odoo Enterprise modeli — müştərinin məlumatı öz serverində/yerli data mərkəzində qalır, amma idarəetmə və yenilənmə mərkəzi paneldən avtomatik aparılır.
  3. **Sürətli, müasir, təhlükəsiz bünövrə:** Python/FastAPI + PostgreSQL 16 Forced RLS + React 19/TypeScript + Agentic AI (təhlükəsiz `PolicyService` + `Approvals` çərçivəsində).

### 1.2 Dəyişməz Arxitektura Qanunları
1. **Core təmiz qalır (`core/`):** Sıfır ölkə kodu, sıfır vertikal (təhsil/klinika/restoran) kodu.
2. **Vertikallar yalnız Plugin SDK ilə:** `education/` dərhal core-dan ayrılır; gələcək sahə modulları ayrıca paket kimi qoşulur.
3. **Sıfır `float`, 2-rəqəmli valyuta yekunları:** Vahid qiymətlər `NUMERIC(20,6)` qala bilər, amma sənəd yekunları, vergilər, ödənişlər və GL yazılışları **ISO-4217 minor unit** (`0.01` AZN/USD/EUR) ilə `ROUND_HALF_UP` yuvarlaqlaşdırılır.
4. **Avtomatik, geri dönməz (append-only) mühasibatlıq:** Hər təsdiqlənmiş əməliyyat (faktura, ödəniş, alış, anbar, maaş, amortizasiya) avtomatik olaraq balanslaşdırılmış mühasibat yazılışı yaradır (şirkət seçiminə görə `draft` və ya auto-`posted`).
5. **AI heç vaxt `PolicyService` və `Approvals`-ı keçmir:** Bütün AI əməliyyatları audit olunur və kritik maliyyə təsdiqləri insan təsdiqi ilə icra olunur.

---

## 2. Ümumi İcra Xəritəsi (2026–2030)

```mermaid
flowchart LR
    F0["Faza 0 (Həftə 1-2)\nTəhlükəsizlik + P0 Maliyyə Baqları"]
    F1["Faza 1 (Həftə 3-8)\nMaya Dəyəri + Auto-GL + Multivalyuta + UX"]
    F2["Faza 2 (Ay 3-5)\nAZ 2026 Vergi + e-Qaimə + Bank/Kassa"]
    F3["Faza 3 (Ay 6-8)\nHR + 2026-2028 Payroll + ƏMAS"]
    F4["Faza 4 (Ay 9-12)\nGömrük + E-Kassa + ƏV + Fleet + Bot"]
    F5["Faza 5 (2027)\nE-ƏNQ AYNA + Open Banking + SİMA + Mobil"]
    F6["Faza 6 (2028-2030)\nAgentic AI + SAF-T + Markalanma + ESG + Region"]

    F0 --> F1 --> F2 --> F3 --> F4 --> F5 --> F6
```

---

## 3. FAZA 0 — Təhlükəsizlik Təcili Yardımı və P0 Maliyyə Baqları (Həftə 1–2) ✅ TAMAMLANIB (2026-12-21, miqrasiya `20261221_0010`)

> [!NOTE]
> **Faza 0 tam icra olunub və testlərdən keçib.** Növbəti aktiv mərhələ: **Faza 1 (Bölmə 4)**.

### 3.1 Kritik Təhlükəsizlik Bağlamaları (Backend & Deploy)
- [x] **P0-SEC-1 — Privilege Escalation bağlanması (`core/users_service.py`):**
  - `assign_role`: Çağırıcı istifadəçinin təyin etdiyi `role_id`-dəki **bütün icazələrə həmin `scope_type`/`scope_id` səviyyəsində** sahib olduğunu yoxla (`PolicyService.can_all_at_scope`).
  - `create_role`: `list_effective_permissions()` əvəzinə tenant-səviyyəli scope-aware icazə yoxlaması (`list_tenant_scoped_permissions`).
  - `admin_reset_password`: Yalnız hədəf istifadəçinin bütün icazələrinə sahib olan (və ya `Tenant Admin`) şəxs onun şifrəsini sıfırlaya bilsin.
  - `revoke_role_assignment` & `set_user_active(False)`: Son aktiv `Tenant Admin`-in silinməsini/deaktivasiyasını blokla.
- [x] **P0-SEC-2 — `BYPASSRLS` Migrator İzolyasiyası (`deploy/linux/`, `core/config.py`):**
  - `COREBASE_DATABASE_MIGRATOR_URL`-u `/etc/corebase/app.env`-dən çıxar, `/etc/corebase/migrator.env` (`chmod 0600`, `chown root:root`) faylına köçür.
  - `corebase.service` və `corebase-worker.service` yalnız `corebase_app` URL-ini oxusun; `validate_production_settings` runtime-da migrator URL-i tələb etməsin.
- [x] **P0-SEC-3 — DB Rolu və FK Sərtləşdirilməsi (Yeni Miqrasiya `20261221_0010`):**
  - `REVOKE INSERT, UPDATE, DELETE ON TABLE alembic_version FROM corebase_app;`
  - `REVOKE INSERT ON TABLE tenants FROM corebase_app;`
  - `fk_edu_student_docs_attachment` FK-sını kompozit `(tenant_id, attachment_id) -> core_attachments(tenant_id, id)` et.
  - `users` üçün case-insensitive `UNIQUE INDEX (tenant_id, lower(email))` + `lower(email)` indeksi.
  - `role_assignments` və `approvals` üçün çatışmayan unikal indekslər; `sessions(expires_at)` indeksi.
- [x] **P0-SEC-4 — Event Loop DoS & Rate Limiter Düzəlişi:**
  - `hash_password` / `verify_password` (Argon2id) və `attachments_service.py` fayl oxuma/yazma əməliyyatlarını `asyncio.to_thread()`-ə keçir; download-u `StreamingResponse` et.
  - `SlidingWindowRateLimiter` (`core/middleware.py`): Maksimum açar limitində LRU/FIFO eviction əlavə et; `nginx.conf`-da `limit_req_zone` (login, password, upload, export) qur; login-də dummy Argon2id hash ilə timing oracle-ı bağla; `409` multi-tenant email enumeration mesajını aradan qaldır.
- [x] **P0-SEC-5 — Backup/Restore & Attachment Qoruması:**
  - `backup.sh` və `restore.sh`-da DB URL-ini CLI arqumenti yerinə `PGPASSFILE`/env-dən oxut; `age` və ya `gpg` şifrələmə əlavə et; `pg_dump -Fc` (custom format) istifadə et; `restore.sh` servisləri dayandırıb bərpa sonrası ownership düzəltsin.
  - `attachments_service.py`: Tenant üzrə disk kvotası, `company_id` yoxlaması, və `posted`/`locked` sənədlərdə fayl silmə/dəyişmə qadağası (`register_attachment_guard`).
- [x] **P0-SEC-6 — Lisenziya & Outbox Düzəlişi:**
  - `current_license().is_valid` yoxlanışını middleware-də runtime-da yoxla; `users_service.py`-da `max_users` üçün `pg_advisory_xact_lock`; `modules_service.py`-da lisenziya yoxlaması.
  - `core/worker.py`: SMTP/handler çağırışını açıq claim tranzaksiyasından çıxar (claim → commit → execute → finalize), `last_error` sütunu əlavə et, graceful `SIGTERM` drain əlavə et.

### 3.2 Kritik Maliyyə, Faktura və Multi-Company Baqları
- [x] **P0-FIN-1 — Kredit Nota (Credit Note) tam düzəlişi:**
  - `connectors/accounting_drafts.py`: `inv.doc_type == "credit_note"` olduqda Debet/Kredit yönünü tərsinə çevir (Debit Revenue + Output VAT, Credit AR).
  - `invoicing/service.py`: `issue_credit_note` orijinal fakturanın `amount_due` və `status`-unu azaltsın; qismən (partial) kredit nota dəstəyi əlavə et.
- [x] **P0-FIN-2 — Tarixi AR Aging (`invoicing/service.py`):**
  - `receivables_aging(as_of=...)`: `issue_date <= as_of` olan fakturaları götür və `payment_date <= as_of` olan ödənişləri + `as_of`-a qədər olan kredit notaları çıxaraq dəqiq tarixi qalıq hesabla.
- [x] **P0-FIN-3 — Valyuta Minor-Unit Yuvarlaqlaşması (`core/money.py`):**
  - Sənəd yekunları, vergi və ödənişlər üçün `quantize_currency(amount, currency)` (`0.01`, `ROUND_HALF_UP`) tətbiq et — sub-qəpik qalıq problemini kökündən bitir.
- [x] **P0-FIN-4 — Multi-Company Sızıntısının Bağlanması:**
  - Bütün `list_*` və hesabat endpoint-lərinə (`sales`, `invoicing`, `purchase`, `inventory`, `accounting`, `education`, `banking_fx`, `exports`) məcburi `company_id` filtri və `PolicyService.allowed_company_ids` yoxlaması əlavə et.
- [x] **P0-FIN-5 — Qanuni Faktura Toxunulmazlığı & Kiçik Kritik Düzəlişlər:**
  - `void_invoice`: Yalnız `draft` fakturaları ləğv etsin; `issued` faktura yalnız Kredit Nota ilə ləğv olunsun.
  - `update_invoice_fiscal_ref`: `model_fields_set` + optimistic `version` yoxlaması; `org_service.py` `PATCH`-lərdə `model_fields_set`.
  - `purchase/router.py`: `GET /orders/{id}`, `GET /bills/{id}`, `PATCH /bills/{id}`, `POST /bills/{id}/void` mount et; `post_bill`-də boş sətir yoxlaması; `PurchaseBill`-ə `eqaime_number` əlavə et.
  - `accounting/models.py`: ORM constraint-i miqrasiya `0009`/`0010` ilə sinxronlaşdır; Four-eyes SoD-u şirkət ayarına (`require_four_eyes: bool` + `trg_acct_je_four_eyes`) bağla ki, 1 mühasibli KOB-lar işləyə bilsin.

### 3.3 Kritik Frontend Baqları
- [x] **P0-FE-1:** `Modal` (`ui.tsx`) scroll-lock sayğac və Escape stack baqını düzəlt; fokus trap əlavə et.
- [x] **P0-FE-2:** `ConfirmDialog` komponenti yarat və bütün geri dönməz əməliyyatlara qoş (Void, Issue, Credit Note, Close Period, Post Entry/Bill, Deactivate User, Revoke Role, Reverse Stock/Entry, Archive Price, Delete Attachment/Score/Document).
- [x] **P0-FE-3:** `OverviewPage` saxta `"Healthy"` statusunu real `/ready` sorğusuna bağla; `PartiesPage` qarışıq valyuta toplamasını valyutaya görə qruplaşdır; `MovementsPage`-ə Məhsul (SKU/Ad) və Anbar sütunlarını əlavə et; bütün səhifələrdə çatışmayan `isError` yoxlamasını əlavə et; `PurchaseOrdersPage` və `VendorBillsPage` düymələrinə `disabled={mut.isPending}` qoy; `LineItemsEditor`/`EntriesPage` array index `key`-lərini unikal ID-yə çevir.

**Faza 0 Exit Gate:** Bütün P0 təhlükəsizlik testləri (privilege escalation negative test, RLS/FK test, async Argon2 load test), kredit nota & tarixi aging riyazi testləri və frontend smoke testləri 100% yaşıl keçir.

---

## 4. FAZA 1 — Real ERP Bünövrəsi və Frontend Modernizasiyası (Həftə 3–8)

### 4.1 Anbar Maya Dəyəri (Inventory Costing) & Avtomatik Subledger → GL ✅ TAMAMLANIB (2026-12-21, miqrasiya `20261221_0011`)
- [x] **Məhsul FK və Növləri:** `Sales*Line`, `InvoiceLine`, `Purchase*Line` cədvəllərinə `product_id` (FK → `inventory_products`) əlavə et; `Product`-a `product_type` (`storable`, `service`, `consumable`), `category_id`, `barcode`, `valuation_method` (`avco` / `fifo`), `income_account_id`, `expense_account_id`, `inventory_account_id` əlavə et.
- [x] **Maya Dəyəri Mühərriki (AVCO & FIFO):**
  - `StockLedgerEntry`-yə `unit_cost`, `total_cost`, `balance_value_after` əlavə et (`inventory_fifo_layers` cədvəli ilə).
  - Mal qəbulu (`receive`) alış qiyməti ilə orta çəkili dəyəri (`AVCO`) və ya `FIFO` qatını yeniləyir.
  - Mal satışı/çıxışı (`ship`) cari maya dəyəri ilə avtomatik **COGS (`701` Debet / `205` Kredit)** hesablayır.
  - Yeni hesabat: **Anbar Dəyər Qalığı Hesabatı (`GET /api/v1/inventory/valuation`)**.
- [x] **Avtomatik Müxabirləşmə (`connectors/auto_gl.py` + `core/hooks.py`):**
  - Şirkət üzrə default hesab xəritəsi (`CompanyAccountingDefaults` + 1-klik `POST /accounting/defaults/auto-configure`).
  - Faktura/kredit nota rəsmiləşəndə, ödəniş qəbul ediləndə, alış fakturası post olunanda, təchizatçı ödəniləndə və anbar hərəkəti olanda avtomatik balanslaşdırılmış mühasibat yazılışı yaranır (`draft` və ya `posted`).

### 4.2 Tam Multivalyuta Mühasibatlığı (IAS 21) & Maliyyə Hesabatları ✅ TAMAMLANIB (2026-12-21, miqrasiya `20261221_0011`)
- [x] `JournalEntry` & `JournalLine`: `currency`, `fx_rate`, `base_currency`, `base_debit`, `base_credit` (şirkətin funksional valyutasında — `AZN`).
- [x] `cbar_rates` cədvəli: CBAR məzənnələrini bazaya yazan persist/sync endpoint-i + manual rate upsert + həftəsonu/bayramlarda son iş günü fallback-i.
- [x] **Realized FX Gain/Loss:** Xarici valyuta fakturasını/alış fakturasını fərqli məzənnə ilə ödəyəndə avtomatik məzənnə fərqi (`611`/`731`) yazılışı.
- [x] **Unrealized FX Revaluation:** `POST /api/v1/accounting/fx-revaluation` ilə xarici valyuta qalıqlarının IAS 21 yenidənqiymətləndirmə yazılışı.
- [x] `Trial Balance`, `Balance Sheet`, `Income Statement`: Artıq `base_debit`/`base_credit` üzərindən **bütün valyutaları AZN ekvivalentində** göstərir; `Account Activity` valyuta + məzənnə + əməliyyat məbləği + AZN ekvivalenti göstərir.
- [x] `JournalLine`-a `party_id` (analitika) və `cost_center_id` (`acct_cost_centers`) əlavə edildi; Draft yazılışları redaktə/silmək üçün `GET/PATCH/DELETE /entries/{id}` əlavə edildi.
- [x] **İl Sonu Bağlanması:** `POST /api/v1/accounting/close-fiscal-year` bütün `6xx`/`7xx` hesabları `801` → `341` hesabına bağlayan rəsmi yazılış yaradır; `close_period` açıq draft-lar varsa `409` ilə blok edir.

### 4.3 Enterprise Core İmkanları & Plugin SDK v1
- [ ] **`education/` Modulunun Çıxarılması:** Rəsmi **CoreBase Plugin Interface** (`register_module()`, migrations namespace, permissions, routes, frontend lazy manifest) yarat və `education/` modulunu ayrıca `corebase-plugin-education` paket/repo-suna köçür.
- [ ] **Təhlükəsizlik & Auth:** TOTP MFA (2FA), self-service şifrə sıfırlama (Outbox email ilə), aktiv sessiyalar siyahısı + `logout-all` + avtomatik sessiya təmizləmə.
- [ ] **Core Alətlər:** Maliyyə ili üzrə sıfırlanan sənəd nömrələnməsi (`INV-2026-00001`), S3/MinIO object storage sürücüsü, server-side **PDF generasiyası** (WeasyPrint / Playwright), Prometheus `/metrics` + Sentry/error tracking.
- [ ] **Sales & Purchase Tamamlanması:** `SalesPrice` tətbiqi, sətir/ümumi endirimlər, ödəniş şərtləri, qismən təhvil/qəbul, stok rezervasiyası (ATP), Deal → Quotation çevirməsi, Purchase AP Aging.

### 4.4 Frontend Tam Modernizasiyası & 100% Düzgün Azərbaycan Dili
- [ ] **Routing:** TanStack Router / React Router v7 — tam deep-linking (`/invoicing/invoices/:id`, `/crm/deals/:id`), URL-synced filtrlər/axtarış/səhifələmə, unsaved-changes guard, `activeCompanyId` URL/`localStorage`-da saxlansın və **bütün** modulları filtr etsin.
- [ ] **Shared Primitives:**
  - Vahid `<DataTable>` (axtarış, sütun sort, səhifə ölçüsü, bulk select, loading skeleton, error state).
  - `<AsyncCombobox>` (server-side axtarış — 100 sətirlik kəsilməni bütün sistemdə ləğv et).
  - `<ToastProvider>` (bütün əməliyyatlarda vizual təsdiq), `<CommandPalette>` (`Ctrl+K` qlobal axtarış).
  - `react-hook-form` + `zod` (monolit 900-sətirlik səhifələri böl, `CustomersPage`/`VendorsPage` duplikasiyasını birləşdir).
- [ ] **Çatışmayan CRUD & UX:** Bütün əsas entity-lər üçün Edit/Deactivate UI; `EntriesPage`-də yazılış detallarına baxış + canlı Debet=Kredit göstəricisi; `OverviewPage`-də real KPI qrafikləri (Gəlir, Nağd axın, Gecikən AR/AP, Azalan stok, Gözləyən təsdiqlər); `prefers-reduced-motion` + tam a11y (klaviatura naviqasiyası).
- [ ] **100% Peşəkar Azərbaycan Dili:** Bütün hardcode ingilis mətnlərini və status enum-larını `t()`-yə keçir; mühasibat terminlərini düzəlt (`Post → Müxabirləşdir`, `Issue → Rəsmiləşdir`, `Confirm → Təsdiqlə`, `Verify → Yoxla`, `Create Bill → Alış fakturası yarat`, `Stock → Anbar qalığı`, `As of → Tarixinə`, `Export Excel → Excel-ə ixrac et`); tarix timezone baqını və lokal rəqəm formatını düzəlt.
- [ ] **Testlər:** Vitest komponent testləri + əsas E2E ssenarilər (Lead → Quote → Order → Ship → Invoice → Payment → GL → Balance Sheet) üçün Playwright test paketi.

---

## 5. FAZA 2 — Azərbaycan 2026 Tam Lokalizasiya Paketi (Ay 3–5)

> **Hədəf:** İstənilən Azərbaycan KOB və orta biznes şirkəti CoreBase ilə 1C olmadan tam qanuni mühasibatlıq və vergi uçotu apara bilsin.

### 5.1 Tam MMUS / IFRS Azərbaycan Hesablar Planı & Hesabatları
- [ ] **100+ hesablı rəsmi iyerarxik AZ Hesablar Planı (`localization/az/`):**
  - `101–199` Uzunmüddətli aktivlər (`111` Əsas vəsaitlər, `112` Yığılmış amortizasiya, `101` Qeyri-maddi aktivlər)
  - `201–299` Qısamüddətli aktivlər (`201` Xammal, `205` Mallar, `211` Alıcılar, `221` Kassa, `223` Bank, **`226` ƏDV Depozit Hesabı**, `241` Əvəzləşdirilən ƏDV, `243` Verilmiş avanslar, `244` Təhtəlhesab şəxslər)
  - `301–344` Kapital (`301` Nizamnamə kapitalı, `341` Bölüşdürülməmiş mənfəət)
  - `401–545` Öhdəliklər (`521` Vergi öhdəlikləri, `522` DSMF/İTS/İSİ öhdəlikləri, `531` Malsatanlar, `533` Əməkhaqqı öhdəliyi, `543` Alınmış avanslar)
  - `601–641` Gəlirlər (`601` Satış, `611` Məzənnə fərqi gəliri)
  - `701–761` Xərclər (`701` Satışın maya dəyəri, `711` Kommersiya, `721` İnzibati, `731` Məzənnə fərqi zərəri)
  - `801` Ümumi mənfəət/zərər, `901` Mənfəət vergisi xərci.
- [ ] **Rəsmi Maliyyə və Mühasibatlıq Hesabatları:**
  - **Baş Kitab (General Ledger)** — tarix aralığında açılış qalığı, dövriyyə, bağlanış qalığı.
  - **Pul Vəsaitlərinin Hərəkəti Hesabatı (Cash Flow Statement — IAS 7)** — əməliyyat, investisiya, maliyyələşmə.
  - **Üzləşmə Aktı (Akt Sverki)** — müştəri və təchizatçı ilə tarix aralığında bütün sənədlər, ödənişlər və son qalıq (imza/möhür bloklu rəsmi PDF).
  - **Vəkalətnamə (Etibarnamə)**, **Qiymət Təklifi**, **Təhvil-Təslim Aktı**, **Qaimə-Faktura** rəsmi PDF şablonları.

### 5.2 E-Qaimə (EVHF) & Qanuni ƏDV Depozit Uçotu
- [ ] **E-Qaimə XML Generator & Importer (`localization/az/eqaime.py`):**
  - DVX `e-taxes.gov.az` XSD/XML sxeminə tam uyğun satış e-Qaimə XML ixracı (xüsusi simvolların düzgün escape edilməsi, malların/xidmətlərin kodlaşdırılması, düzəliş/ləğv qaimələri).
  - Portaldan yüklənmiş alış e-Qaimə XML-lərinin birbaşa `PurchaseBill` qaralamasına import edilməsi.
  - E-Qaimə status dövrü (`draft` → `xml_exported` → `sent` → `approved` / `rejected` / `adjusted`).
- [ ] **Qanuni ƏDV Depozit Hesabı (`226`) & VM m. 175 Əvəzləşdirmə Mühərriki:**
  - Hər alış fakturasının ödənişini **əsas məbləğ** (təchizatçının bank hesabına) və **ƏDV məbləği** (ƏDV depozit hesabına `226`) olaraq iki ayrı sətirdə izləmək.
  - `company_vat_summary` yalnız aşağıdakı 3 şərt ödəndikdə Input VAT-ı əvəzləşdirməyə daxil edir: (1) təsdiqlənmiş `eqaime_number` var, (2) əsas məbləğ qeyri-nağd ödənilib, (3) ƏDV məbləği ƏDV depozit hesabına köçürülüb.
  - Bütün valyuta dövriyyələrini əməliyyat gününün CBAR məzənnəsi ilə **AZN**-ə çevirib hesablayır.

### 5.3 2026 Azərbaycan Vergi Məcəlləsi — Tam Rejimlər & Bəyannamə Çıxarışları
- [ ] `Company` modelinə `tax_regime` (`simplified_2`, `simplified_catering`, `profit_micro`, `profit_standard`, `vat_payer`), `is_vat_payer`, `voen_type` (`legal` / `individual`), `accounting_method` (`cash` / `accrual`) sahələri.
- [ ] **VÖEN Doğrulaması:** 10 rəqəmli format yoxlaması (hüquqi `...1` / fiziki `...2`) + kontragent kartında vergi statusu.
- [ ] **Bütün Vergi Qaydaları (Effective-Dated):**
  - **ƏDV 18% / 0% / Azad** + **Qeyri-rezidentə Reverse-Charge ƏDV 18% (VM m. 169)**.
  - **Sadələşdirilmiş Vergi:** 2% ümumi; **2026 ictimai iaşə: 8% nağd / 6% POS-terminal (nağdsız)**.
  - **200,000 AZN ƏDV Qeydiyyat Həddi Monitoru:** Son 12 aylıq ardıcıl dövriyyəni izləyir (2026 qaydasına uyğun pərakəndə/iaşə POS nağdsız dövriyyəsinə **0.5 əmsalı** tətbiq edərək!) və 80%/90%/100% hədlərində xəbərdarlıq verir.
  - **Mənfəət Vergisi (20%):** Mikro sahibkarlıq **75% güzəşti** (orta illik ≥3 işçi və sosial sığorta borcu olmamaq şərtini avtomatik yoxlayır!), vergidən çıxılan / çıxılmayan xərclər bölgüsü, müvəqqəti fərqlər.
  - **ÖMV (Ödəmə Mənbəyində Vergi):** Dividend 5%, icarə/faiz/royalti/qeyri-rezident xidmətləri 10% (və 4%/6%/14% xüsusi dərəcələr).
  - **Əmlak (1%), Torpaq, Aksiz** hesablamaları.
- [ ] **Bəyannamə Hazırlıq Çıxarışları (Excel/XML):** ƏDV Bəyannaməsi (və əlavələri), Sadələşdirilmiş Vergi Bəyannaməsi, Mənfəət Bəyannaməsi, ÖMV Bəyannaməsi və Dövlət Statistika Komitəsi hesabatları üçün hazır cədvəllər.

### 5.4 Kassa, Bank-Client, Avans Hesabatı və Ezamiyyə
- [ ] **Kassa Modulu (`cash/`):**
  - Rəsmi **Kassa Mədaxil Orderi (KMÖ)** və **Kassa Məxaric Orderi (KMİ)** (şəxsiyyət vəsiqəsi məlumatları + qoparılan qəbz PDF).
  - **Kassa Kitabı** (günlük açılış/daxilolma/xərc/bağlanış).
  - **Nağdsız Hesablaşmalar Haqqında Qanun limiti nəzarəti** (aylıq 15,000 AZN / 30,000 AZN nağd xərc limiti xəbərdarlığı!).
- [ ] **Real Bank-Client & Xəzinədarlıq (`banking/`):**
  - Persisted `BankAccount`, `BankStatement`, `BankTransaction` (həm daxilolan, həm çıxan ödənişlər, bank komissiyası, ƏDV depozit köçürməsi, valyuta konvertasiyası).
  - **Kapital Bank (Birbank Biznes), PASHA Bank, ABB, AccessBank, Bank Respublika** CSV/Excel/MT940 parser-ləri + real **Reconcile (Uyğunlaşdır)** düyməsi (avtomatik `Payment` + `JournalEntry` yaradır, dublikat və substring baqı yoxdur).
  - **Ödəniş Tapşırığı (Payment Order)** yaratma və toplu ixrac.
- [ ] **Avans Hesabatı & Ezamiyyə (`expenses/`):**
  - Təhtəlhesab şəxsə pul verilməsi (`244`), xərc qəbzlərinin/e-Qaimələrin yüklənməsi, təsdiq axını, qalığın kassaya qaytarılması və ya əlavə ödəniş.
  - **Ezamiyyə vərəqəsi** (ölkədaxili/xarici qanuni gündəlik normalar, yol və mehmanxana xərcləri, gəlir vergisindən azad normativ nəzarəti).

---

## 6. FAZA 3 — Kadrlar, 2026–2028 Əməkhaqqı (Payroll) və ƏMAS / e-Sosial (Ay 6–8)

- [ ] **Kadr Uçotu (HR Core):**
  - İşçi kartı (FİN, ŞV seriya/nömrəsi, SSN, bank IBAN, ünvan, təhsil, hərbi uçot).
  - Struktur (Departamentlər, Vəzifələr, **Ştat Cədvəli** — `Tam`, `3/4`, `1/2`, `1/4` ştat vahidi).
  - Əmək müqavilələri (Əsas / Əlavə iş yeri, müddətli/müddətsiz, sınaq müddəti, işə qəbul/köçürmə/xitam əmrləri PDF).
  - **İstehsalat Təqvimi & İş Vaxtı Uçotu Tabeli (Timesheet):** Azərbaycanın rəsmi bayram və qeyri-iş günləri, iş saatı, gecə/bayram/əlavə iş saatı, məzuniyyət (əsas/əlavə/sosial/ödənişsiz), xəstəlik vərəqəsi (bülleten — ilk 14 gün işəgötürən, sonrası DSMF).
- [ ] **2026–2028 Effective-Dated Əməkhaqqı Mühərriki (`localization/az/payroll.py`):**
  - **Özəl qeyri-neft gəlir vergisi (avtomatik il keçidi):**
    - **2026:** ≤2,500 AZN → **3%** (200 AZN güzəştlə); 2,500–8,000 → `75 + 10%`; >8,000 → `625 + 14%`.
    - **2027:** ≤2,500 AZN → **5%** (avtomatik 01.01.2027-də aktivləşir).
    - **2028:** ≤2,500 AZN → **7%** (avtomatik 01.01.2028-də aktivləşir).
    - Dövlət/neft-qaz sektoru (14% / 25%) və vergi güzəştli kateqoriyalar (şəhid ailəsi, əlillik və s. — VM m. 102).
  - **DSMF:** ≤8,000 AZN (işçi 3%/10%, işəgötürən 22%/15% pilləli); **>8,000 AZN → 21%** (10% işçi + 11% işəgötürən).
  - **İTS (İcbari Tibbi Sığorta):** ≤8,000 AZN (2% işçi + 2% işəgötürən); >8,000 AZN (0.5% + 0.5%).
  - **İSİ (İşsizlikdən Sığorta):** 0.5% işçi + 0.5% işəgötürən.
  - **Hesablamalar:** Məzuniyyət haqqı (son 12 ay orta əməkhaqqı / 30.4), bülleten, son haqq-hesab (istifadə olunmamış məzuniyyət kompensasiyası), bonus/mükafat, aliment/tutulmalar.
  - **Avtomatik Müxabirləşmə:** Maaş cədvəli təsdiqlənəndə `721/701` → `533` (Əməkhaqqı), `521` (Gəlir vergisi), `522` (DSMF/İTS/İSİ) avtomatik yazılır.
- [ ] **ƏMAS / e-Sosial & Bank İxracları:**
  - ƏMAS müqavilə bildirişi üçün saha-saha hazır dəyərlər (o cümlədən §6 `6.1.1`/`6.1.2` DSMF sahələri) + rəsmi API açıldıqda birbaşa sinxronizasiya protokolu.
  - **Vahid Bəyannamə** (DSMF + Gəlir vergisi + İTS + İSİ) hazır çıxarışı.
  - Bank əməkhaqqı reyestri (Kapital / PASHA / ABB toplu maaş yükləmə faylı) + işçilərə fərdi **Hesablaşma Vərəqəsi (Payslip PDF)**.

---

## 7. FAZA 4 — Sektor Genişlənməsi, POS/E-Kassa və Fleet Ops (Ay 9–12)

### 7.1 Ticarət, Distribüsiya və İdxal Paketi
- [ ] **Gömrük Bəyannaməsi (YGB) & Landed Cost:** İdxal əməliyyatında gömrük rüsumu, idxal ƏDV-si, beynəlxalq nəqliyyat, sığorta və broker xərclərini malların maya dəyərinə (dəyər/çəki/say üzrə) proporsional paylamaq.
- [ ] **Təkmil Anbar (WMS Lite):** Barkod çapı & skan, partiya/lot nömrəsi, son istifadə tarixi (FEFO — qida/dərman), seriya nömrəsi (elektronika), anbar rəf/hücrələri (bins), ölçü vahidi konversiyası (qutu ↔ ədəd ↔ kq), 3-tərəfli alış yoxlaması (PO ↔ Qəbul ↔ Bill).

### 7.2 Pərakəndə, Xidmət və Yeni Nəsil E-Kassa (NKA)
- [ ] **POS İnterfeysi:** Sürətli toxunma/klaviatura satış ekranı, barkod oxuyucu, qarışıq ödəniş (nağd + kart), qaytarma çeki, növbə açma/bağlama, X/Z-hesabat, oflayn növbə.
- [ ] **E-Kassa (NKA) Sürücü Qatı (`localization/az/ekassa/`):** **Omnitech, AzSmart, NBA, Sunmi** NKA cihazlarının lokal/cloud API-ları ilə real-time fiskal çek çapı və geri qaytarma.

### 7.3 Əsas Vəsaitlər (Fixed Assets) & İstehsalat (Light MRP)
- [ ] **Əsas Vəsaitlər (`assets/`):** Mədaxil, istismara vermə, aylıq avtomatik amortizasiya jurnalı — həm **Vergi Məcəlləsi m. 114** kateqoriyalı azalan qalıq (binalar 7%, maşın/avadanlıq 20%, nəqliyyat/kompüter 25% və s.), həm **IFRS xətti amortizasiya** paralel izlənməsi, təmir xərci limiti, inventarizasiya (QR etiketlə), satış/silinmə.
- [ ] **İstehsalat (Light MRP) & Xərc Mərkəzləri:** Reseptura (BOM), istehsalat sifarişi, xammalın avtomatik anbardan silinməsi və hazır məhsulun maya dəyəri ilə mədaxili; Layihə/Filial üzrə **Cost Center P&L**.

### 7.4 Private-Server Fleet Control Plane, WhatsApp/Telegram Bot & Public API
- [ ] **Fleet Control Plane:** 50–500 müştəri serverinin mərkəzi monitorinqi (versiya, `/ready`, CPU/RAM/disk, backup statusu, lisenziya müddəti) + tək kliklə rollback-li yenilənmə orkestratoru.
- [ ] **WhatsApp Business & Telegram Executive Bot:**
  - Rəhbər üçün alış/ödəniş/xərc təsdiqi (1 düymə `Approve`/`Reject` — `Approvals` moduluna bağlı).
  - Gündəlik 18:00 kassa/bank/satış/gecikən borc xülasəsi.
  - Müştəriyə avtomatik PDF qaimə, ödəniş xatırlatması və Üzləşmə Aktı göndərişi.
- [ ] **Public REST API v1, API Keys & Outbound Webhooks:** Saytlar, e-ticarət (Umico/Birmarket, Shopify, WooCommerce), IP Telefoniya (Asterisk/Zadarma) və BI (Power BI/Metabase) inteqrasiyaları üçün.

---

## 8. FAZA 5 — 2027 Azərbaycan Rəqəmsal Dövlət & Maliyyə İnteqrasiyaları (2027)

- [ ] **Elektron Əmtəə-Nəqliyyat Qaiməsi (E-ƏNQ / AYNA) — Son tarix: 1 İyul 2027-dən ƏVVƏL!**
  - Anbar çıxışı və təhvil sənədlərinə sürücü, nəqliyyat vasitəsi, marşrut və yük məlumatlarının əlavə edilməsi; AYNA/DVX E-ƏNQ inteqrasiyası (2% cərimədən tam qorunma).
- [ ] **2027 Qanunvericilik Yenilikləri (01.01.2027):**
  - Özəl sektor 5% gəlir vergisi keçidi (avtomatik effective-dated).
  - **ƏDV Depozit Hesabından (`226`) DSMF-yə (`522`) birbaşa köçürmə** dəstəyi.
  - Beynəlxalq avtomobil yükdaşıma üzrə 50% vergi güzəşti profili.
- [ ] **CBAR Open Banking (AISP + PISP) & AniPay:**
  - `bankapi.az` Open Banking standartı ilə bütün Azərbaycan banklarından real-time balans və çıxarış çəkilməsi (AISP) + birbaşa ERP-dən bank ödənişi başlatma (PISP).
  - PDF fakturalarda dinamik **AniPay / QR ödəniş kodu** (müştəri skan edib ödəyən kimi faktura avtomatik bağlanır).
- [ ] **SİMA İmza / SİMA KYC & ASAN Finans:**
  - Müqavilə, Təhvil-Təslim Aktı, Üzləşmə Aktı, e-Qaimə və daxili təsdiqlərin **SİMA İmza** (SIM kartsız bulud imzası) ilə imzalanması.
  - VÖEN/FİN ilə **ASAN Finans / SİMA KYC** üzərindən kontragent və işçi məlumatlarının avtomatik doldurulması və etibarlılıq yoxlaması.
- [ ] **Offline-First Mobil / PWA Tətbiqləri:**
  - **Anbarçı PWA:** Telefonla barkod/QR qəbul, inventarizasiya, yerdəyişmə.
  - **Ekspeditor / Van-Selling PWA:** Distribüsiya komandaları üçün oflayn sifariş, GPS marşrut, yerində çek/qaimə.

---

## 9. FAZA 6 — Agentic AI, SAF-T, Markalanma, ESG & Regional Ekspansiya (2028–2030)

### 9.1 Agentic AI — CoreBase Copilot & Avtonom Agentlər
> Bütün AI agentləri yalnız `PolicyService`, `Approvals` və `AuditLog` üzərindən işləyir.
- [ ] **Multimodal Sənəd Agentləri (OCR/VLM):** WhatsApp/Telegram/email-dən gələn PDF faktura, gömrük bəyannaməsi (YGB), kassa çeki, müqavilə və bank çıxarışını oxuyub 99% dəqiqliklə `draft` sənədə çevirmək.
- [ ] **Azərbaycan Dilində CFO / Baş Mühasib Copilot-u:** Təbii dildə sual-cavab, anlıq qrafiklər, **30/60/90 günlük Nağd Pul Axını Proqnozu (Cashflow Forecasting)**, marja analizi.
- [ ] **Proaktiv Risk, Vergi & Anomaliya Agentləri:** Dublikat faktura, şübhəli ödəniş, 200k AZN ƏDV həddi xəbərdarlığı, 75% mikro güzəştin 3 işçi şərti nəzarəti, nağdsız ödəniş limiti xəbərdarlığı, avtonom gündəlik bank/mühasibatlıq uyğunlaşdırması (Continuous Close).

### 9.2 Gələcək Vergi, Təchizat və Dayanıqlılıq Mandatları
- [ ] **Rəqəmsal Markalanma (Track & Trace / DataMatrix):** Aksizli və məcburi nişanlanan malların vahid səviyyəli kodlarının anbar, e-Qaimə və E-Kassa çeklərində avtomatik izlənməsi (2026–2028 sərtləşən VM m. 50-2/58 tələbləri).
- [ ] **SAF-T / E-Audit Generatoru:** DVX-nin məsafədən elektron vergi yoxlaması üçün 1 kliklə standart **SAF-T XML** (yevmiyə, baş kitab, faktura, anbar, əsas vəsaitlər) çıxarışı.
- [ ] **2028 Vergi Keçidi:** Özəl sektor gəlir vergisi **7%** və bütün KOB-lar üçün **1 Avqust 2028 E-ƏNQ** genişlənməsi.
- [ ] **ESG / Yaşıl Maliyyə Modulu (IFRS S1/S2 & CBAR Green Taxonomy):** Bankların 2027 Q1-dən başlayan ESG hesabatlılığına və AB CBAM ixrac tələblərinə uyğun Scope 1–2 karbon izi və yaşıl fəaliyyət hesabatı.
- [ ] **Embedded Finance:** Bank partnyorluğu ilə birbaşa ERP-dən faktura faktorinqi və dövriyyə kapitalı krediti müraciəti.

### 9.3 Regional "1C-dən Köç" Ekspansiyası & Ekosistem
- [ ] **1C Avtomatik Miqrasiya Aləti (`corebase-migrate-1c`):** 1C bazasından Hesablar Planı, Kontragentlər, Məhsullar, Anbar qalıqları və Debitor/Kreditor açılış qalıqlarını 15 dəqiqəyə CoreBase-ə köçürən alət.
- [ ] **Plugin Marketplace & Partnyor Ekosistemi:** Klinika, HoReCa, Tikinti, Logistika, Kənd Təsərrüfatı, Təhsil (`education`) üçün ayrıca plugin kataloqu.
- [ ] **Regional Ölkə Paketləri (`localization/<cc>/`):**
  - `localization/ge/` — **Gürcüstan** (RS.ge e-Waybill / e-Invoice)
  - `localization/uz/` — **Özbəkistan** (Didox / Soliq e-Faktura)
  - `localization/kz/` — **Qazaxıstan** (İS ESF / SNT)

---

## 10. İcra İntizamı, Keyfiyyət Qapıları (DoD) və Ölçüləbilən Hədəflər

### 10.1 Hər PR və Faza Üçün Məcburi Keyfiyyət Qapısı (Definition of Done)
- **Backend:** `ruff check` + `ruff format --check` + `mypy --strict` + real PostgreSQL `pytest` (cross-tenant RLS, negative RBAC, company-scope isolation, concurrency/idempotency, Alembic upgrade/downgrade round-trip) + `pip-audit` + `bandit`.
- **Frontend:** OpenAPI sync (`export_openapi.py` + `npm run api:gen`) + `npm run lint` + `npm run typecheck` + `npm run test` (Vitest) + Playwright E2E + 0 hardcode ingilis mətni + mobil ekran yoxlaması.
- **Təhlükəsizlik & Ops:** Şifrəli backup/restore testi, OWASP Top 10 yoxlaması (Strix pentest hər böyük buraxılışdan əvvəl).

### 10.2 Biznes & Məhsul Hədəfləri (Milestones)
| Mərhələ | Zaman | Məhsul Vəziyyəti | Hədəf Müştəri / Ölçü |
|---|---|---|---|
| **v2.1 Secure Core** | Faza 0–1 sonu (2 ay) | Təhlükəsiz, maya dəyərli, auto-GL, multivalyuta, təmiz UX | İlk 3–5 pilot xidmət/KOB müştərisi |
| **v2.5 AZ-Ready ERP** | Faza 2–3 sonu (8 ay) | Tam AZ 2026 Vergi + e-Qaimə + ƏDV Depozit + Bank/Kassa + Payroll/ƏMAS | 25–50 ödənişli AZ KOB & ticarət müştərisi |
| **v3.0 Industry & Fleet** | Faza 4 sonu (12 ay) | Gömrük + E-Kassa + ƏV + Fleet Control Plane + WhatsApp Bot + Plugin SDK | 100–200 müştəri + ilk 3-cü tərəf pluginlər |
| **v3.5 Digital Gov 2027** | 2027 sonu | AYNA E-ƏNQ + Open Banking PISP + SİMA + Mobil PWA | 300–500 müştəri, 1C-dən kütləvi keçid |
| **v4.0 Regional AI ERP** | 2028–2030 | Agentic AI + SAF-T + Markalanma + ESG + `ge`/`uz`/`kz` + 1C Miqrator | 1,000+ müştəri, regional liderlik |
