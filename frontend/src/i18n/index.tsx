import { createContext, useContext, useEffect, useState } from 'react';
import type { ReactNode } from 'react';

export type Locale = 'en' | 'az';

export const az: Record<string, string> = {
  Workspace: 'İş sahəsi',
  Overview: 'İcmal',
  Parties: 'Tərəfdaşlar',
  'Companies & Branches': 'Şirkətlər və filiallar',
  Settings: 'Ayarlar',
  Account: 'Hesab',
  Navigation: 'Naviqasiya',
  Retry: 'Yenidən cəhd et',
  Valid: 'Etibarlı',
  Invalid: 'Etibarsız',
  'Sign in to CoreBase': 'CoreBase-ə daxil olun',
  Email: 'E-poçt',
  Password: 'Şifrə',
  'Workspace slug (optional)': 'İş sahəsi kodu (istəyə bağlı)',
  'Sign in': 'Daxil ol',
  'Signing in…': 'Daxil olunur…',
  'Sign out': 'Çıxış',
  Companies: 'Şirkətlər',
  Customers: 'Müştərilər',
  Vendors: 'Təchizatçılar',
  'API Status': 'API statusu',
  Healthy: 'Aktiv',
  'New Party': 'Yeni tərəfdaş',
  'Edit Party': 'Tərəfdaşı redaktə et',
  'New Company': 'Yeni şirkət',
  'Edit Company': 'Şirkəti redaktə et',
  'New Branch': 'Yeni filial',
  Search: 'Axtar',
  All: 'Hamısı',
  Name: 'Ad',
  Code: 'Kod',
  Type: 'Növ',
  Role: 'Rol',
  Status: 'Status',
  Active: 'Aktiv',
  Inactive: 'Deaktiv',
  Actions: 'Əməliyyatlar',
  Save: 'Yadda saxla',
  Cancel: 'Ləğv et',
  Create: 'Yarat',
  Edit: 'Redaktə',
  Print: 'Çap et',
  Organization: 'Təşkilat',
  Person: 'Şəxs',
  Currency: 'Valyuta',
  Country: 'Ölkə',
  'Tax ID': 'VÖEN',
  'Tax Regime': 'Vergi rejimi',
  'Legal Address': 'Hüquqi ünvan',
  Bank: 'Bank',
  Seller: 'Satıcı',
  Buyer: 'Alıcı',
  Phone: 'Telefon',
  Previous: 'Əvvəlki',
  Next: 'Növbəti',
  Language: 'Dil',
  Permissions: 'İcazələr',
  'No records found': 'Qeyd tapılmadı',
  'Team & Roles': 'Komanda və rollar',
  'Audit Log': 'Audit jurnalı',
  Approvals: 'Təsdiqlər',
  Users: 'İstifadəçilər',
  Roles: 'Rollar',
  'New User': 'Yeni istifadəçi',
  'New Role': 'Yeni rol',
  'Assign Role': 'Rol təyin et',
  'Change Password': 'Şifrəni dəyiş',
  'Current Password': 'Cari şifrə',
  'New Password': 'Yeni şifrə',
  'Confirm Password': 'Yeni şifrəni təsdiqlə',
  'Reset Password': 'Şifrəni sıfırla',
  'Password updated successfully.': 'Şifrə uğurla yeniləndi.',
  Pending: 'Gözləmədə',
  Approved: 'Təsdiqləndi',
  Rejected: 'Rədd edildi',
  Approve: 'Təsdiqlə',
  Reject: 'Rədd et',
  Deactivate: 'Deaktiv et',
  Activate: 'Aktiv et',
  Deals: 'Sövdələşmələr',
  'New Deal': 'Yeni sövdələşmə',
  Sales: 'Satış',
  Quotations: 'Təkliflər',
  Quotation: 'Qiymət təklifi',
  'New Quotation': 'Yeni təklif',
  Orders: 'Sifarişlər',
  'Price List': 'Qiymət cədvəli',
  Invoicing: 'Fakturalama',
  Invoices: 'Fakturalar',
  Invoice: 'Qaimə-Faktura',
  'Credit Note': 'Kredit notu',
  'New Invoice': 'Yeni faktura',
  Inventory: 'Anbar',
  Stock: 'Stok qalığı',
  Products: 'Məhsullar',
  Warehouses: 'Anbarlar',
  Movements: 'Hərəkətlər',
  Purchase: 'Alış',
  'Purchase Orders': 'Alış sifarişləri',
  'Vendor Bills': 'Təchizatçı fakturaları',
  Accounting: 'Mühasibatlıq',
  'Trial Balance': 'Sınaq balansı',
  'Financial Statements': 'Maliyyə hesabatları',
  'Profit & Loss': 'Mənfəət və zərər',
  'Balance Sheet': 'Balans hesabatı',
  Revenues: 'Gəlirlər',
  Expenses: 'Xərclər',
  'Total Revenue': 'Cəmi gəlir',
  'Total Expense': 'Cəmi xərc',
  'Net Income': 'Xalis mənfəət',
  Assets: 'Aktivlər',
  'Total Assets': 'Cəmi aktivlər',
  Liabilities: 'Öhdəliklər',
  'Total Liabilities': 'Cəmi öhdəliklər',
  Equity: 'Kapital',
  'Current Earnings': 'Cari dövr mənfəəti',
  'Total Liabilities & Equity': 'Cəmi öhdəliklər və kapital',
  Balanced: 'Balanslıdır',
  'Out of balance': 'Balans pozulub',
  'As of': 'Tarixə qədər',
  'Export Excel': 'Excel yüklə',
  'Journal Entries': 'Jurnal qeydləri',
  'Accounting Setup': 'Mühasibatlıq ayarları',
  'AZ Tax & VAT': 'Vergi və ƏDV',
  Activities: 'Fəaliyyətlər',
  'New Customer': 'Yeni müştəri',
  'New Vendor': 'Yeni təchizatçı',
  Payments: 'Ödənişlər',
  'Receivables & Aging': 'Debitor borcları',
  'System & License': 'Sistem və lisenziya',
  Timestamp: 'Tarix və saat',
  Action: 'Əməliyyat',
  Resource: 'Resurs',
  Details: 'Təfərrüatlar',
  'All resources': 'Bütün resurslar',
  'Data Import': 'Məlumat idxalı',
  'Bulk CSV / Excel Onboarding': 'CSV / Excel kütləvi idxal',
  'Opening Stock': 'Başlanğıc qalıq',
  'Download Template': 'Şablon yüklə',
  'Choose File': 'Fayl seç',
  'Validate (Dry Run)': 'Yoxla (Sınaq)',
  'Import Now': 'İdxal et',
  Attachments: 'Əlavə fayllar',
  'Upload File': 'Fayl yüklə',
  'No attachments yet.': 'Hələ əlavə fayl yoxdur.',
  'Import Bank Statement (CSV)': 'Bank çıxarışı idxalı (CSV)',
  'CBAR Official Daily Exchange Rates': 'AMB rəsmi günlük məzənnələri',
  'Load CBAR Rates': 'AMB məzənnələrini yüklə',
  'Delivery Act': 'Təhvil-Təslim Aktı',
  Valued: 'Qiymətli',
  Unvalued: 'Qiymətsiz',
  'Delivering Party (Supplier)': 'Təhvil verən (Təchizatçı)',
  'Receiving Party (Customer)': 'Təhvil alan (Müştəri)',
  'Product / Service': 'Məhsul / Xidmət',
  Unit: 'Vahid',
  Quantity: 'Miqdar',
  Price: 'Qiymət',
  Description: 'Təsvir',
  'Tax %': 'Vergi %',
  'Total Amount': 'Yekun məbləğ',
  'Balance Due': 'Qalıq borc',
  'Delivered by': 'Təhvil verdi',
  'Received by': 'Təhvil aldı',
  'Full Name / Signature / Stamp': 'Ad, Soyad / İmza / Möhür',
  'Internal Note': 'Daxili qeyd',
  'E-qaimə №': 'E-qaimə №',
  'Contract №': 'Müqavilə №',
  'Contract Date': 'Müqavilə tarixi',
  Deal: 'Sövdələşmə',
  Customer: 'Müştəri',
  Vendor: 'Təchizatçı',
  Stage: 'Mərhələ',
  Amount: 'Məbləğ',
  'Log activity': 'Fəaliyyət əlavə et',
  Reference: 'İstinad',
  Lines: 'Sətirlər',
  Total: 'Yekun',
  Subtotal: 'Ara cəm',
  Tax: 'Vergi (ƏDV)',
  Notes: 'Qeydlər',
  'Convert to Order': 'Sifarişə çevir',
  'Receive Stock': 'Anbara qəbul et',
  Confirm: 'Təsdiqlə',
  Deliver: 'Təhvil ver',
  'Ship Stock': 'Anbardan çıxar',
  'Create Invoice': 'Faktura yarat',
  Issue: 'Təsdiq et',
  'Record Payment': 'Ödəniş qeyd et',
  Post: 'Təsdiq et',
  Pay: 'Ödə',
  Date: 'Tarix',
  Method: 'Üsul',
  Due: 'Qalıq borc',
  Warehouse: 'Anbar',
  Product: 'Məhsul',
  'On Hand': 'Mövcud qalıq',
  'Min Stock': 'Min. qalıq',
  'Low stock': 'Az qalıq',
  Transfer: 'Transfer',
  Ship: 'Çıxış',
  Receive: 'Qəbul',
  Count: 'Sayım',
  'Create Bill': 'Faktura yarat',
  'Add to Stock': 'Anbara əlavə et',
  'New PO': 'Yeni alış sifarişi',
  'User ID': 'İstifadəçi ID',
  'Tenant ID': 'İş sahəsi ID',
  'Simplified Tax (2%)': 'Sadələşdirilmiş Vergi (2%)',
  'For Azerbaijan micro & small businesses (Tax Code Art. 220.1) — 2% on issued gross turnover.':
    'Mikro və kiçik sahibkarlar üçün (Vergi Məcəlləsi, maddə 220.1) — ümumi dövriyyədən 2%.',
  'Gross Turnover': 'Ümumi dövriyyə',
  Rate: 'Dərəcə',
  'Simplified Tax Payable': 'Ödəniləcək sadələşdirilmiş vergi',
  'ƏDV (VAT 18%) Summary — Output vs Input': 'ƏDV (18%) İcmalı — Hesablanmış və Əvəzləşdirilən',
  'Calculated from issued Sales Invoices (less Credit Notes) and posted Vendor Bills.':
    'Təsdiqlənmiş satış fakturaları (kredit notları çıxılmaqla) və alış fakturaları əsasında.',
  'Sales Base': 'Satış bazası',
  'Output ƏDV': 'Hesablanmış ƏDV',
  'Purchase Base': 'Alış bazası',
  'Input ƏDV': 'Əvəzləşdirilən ƏDV',
  'Net ƏDV Payable': 'Ödəniləcək xalis ƏDV',
  'Azerbaijan Effective-Dated Tax Rules (AZ Pack)': 'Azərbaycan Vergi Qaydaları (AZ Paketi)',
  'Tax Code of the Republic of Azerbaijan — active rates for selected period.':
    'Azərbaycan Respublikasının Vergi Məcəlləsi — seçilmiş dövr üzrə qüvvədə olan dərəcələr.',
  Kanban: 'Kanban',
  List: 'Siyahı',
  History: 'Tarixçə',
  'Add line': 'Sətir əlavə et',
  'Pick product…': 'Məhsul seç…',
  'Open Balance': 'Açıq qalıq',
  Draft: 'Qaralama',
  Open: 'Açıq',
  Converted: 'Çevrilib',
  Confirmed: 'Təsdiqlənib',
  Delivered: 'Təhvil verilib',
  Issued: 'Təsdiqlənib',
  'Partially Paid': 'Qismən ödənilib',
  Paid: 'Ödənilib',
  Received: 'Qəbul edilib',
  Education: 'Təhsil',
  Students: 'Tələbələr',
  Student: 'Tələbə',
  'New Student': 'Yeni tələbə',
  'Courses & Groups': 'Kurslar və qruplar',
  'Courses Catalog': 'Kurs kataloqu',
  'Active Cohorts & Class Groups': 'Aktiv qruplar və siniflər',
  'New Course': 'Yeni kurs',
  'New Group': 'Yeni qrup',
  Course: 'Kurs',
  'Course Name': 'Kursun adı',
  Category: 'Kateqoriya',
  Duration: 'Müddət',
  'Duration (weeks)': 'Müddət (həftə)',
  weeks: 'həftə',
  'Tuition Fee': 'Təhsil haqqı',
  Installments: 'Hissəli ödəniş',
  'Group Code': 'Qrup kodu',
  'Group Name': 'Qrup adı',
  Capacity: 'Tutum',
  seats: 'yer',
  Instructor: 'Müəllim',
  Room: 'Otaq',
  Schedule: 'Cədvəl',
  'Roster & Tuition': 'Siyahı və ödəniş',
  Attendance: 'Davamiyyət',
  'Class Attendance': 'Dərs davamiyyəti',
  'Session Date': 'Dərs tarixi',
  'Save Attendance': 'Davamiyyəti yadda saxla',
  'Attendance saved successfully.': 'Davamiyyət uğurla yadda saxlanıldı.',
  Enroll: 'Qeydiyyat et',
  Enrolled: 'Qeydiyyatlı',
  Invoiced: 'Fakturalanıb',
  Universities: 'Universitetlər',
  'Partner Universities': 'Tərəfdaş universitetlər',
  'New University': 'Yeni universitet',
  'University Name': 'Universitetin adı',
  'New Program': 'Yeni proqram',
  'Program Name': 'Proqramın adı',
  'University Program': 'Universitet proqramı',
  'Seed Sample EU Universities': 'Nümunə Avropa universitetlərini yüklə',
  'Degree Programs & Score Requirements': 'Proqramlar və imtahan tələbləri',
  'Score Thresholds': 'Bal tələbləri',
  Applications: 'Müraciətlər',
  'New Application': 'Yeni müraciət',
  'Profile Fit': 'Uyğunluq',
  'Profile Fit Screening': 'Profil uyğunluğu yoxlaması',
  'Calculate Fit %': 'Uyğunluğu hesabla (%)',
  'Service Fee': 'Xidmət haqqı',
  'Agency Service Fee': 'Agentlik xidmət haqqı',
  Commission: 'Komissiya',
  'University Commission': 'Universitet komissiyası',
  'Fees & University Commission': 'Xidmət haqqı və komissiya',
  'Invoice Service Fee': 'Xidmət haqqı fakturası yarat',
  'Invoice Commission': 'Komissiya fakturası yarat',
  'Exam Scores': 'İmtahan nəticələri',
  'Add Exam Score': 'İmtahan balı əlavə et',
  'Add Score': 'Bal əlavə et',
  'Document Checklist': 'Sənəd siyahısı',
  'Add Document': 'Sənəd əlavə et',
  'Document Title': 'Sənədin adı',
  Verified: 'Təsdiqlənib',
  Verify: 'Təsdiqlə',
  Unverify: 'Təsdiqi ləğv et',
  'Open Profile': 'Profili aç',
  'Current School': 'Cari məktəb / universitet',
  'Target Intake': 'Hədəf semestr',
  'Preferred Subject': 'İstiqamət / ixtisas',
  Advisor: 'Məsləhətçi',
  'Create New Contact': 'Yeni əlaqə yarat',
  'Link Existing Party': 'Mövcud tərəfdaşı seç',
  'Full Name': 'Tam ad',
  'Attachments & Audit History': 'Əlavə fayllar və tarixçə',
  Appearance: 'Görünüş',
  'Light mode': 'Açıq rejim',
  'Dark mode': 'Qaranlıq rejim',
  'System theme': 'Sistem görünüşü',
  'Document Vault': 'Sənəd bazası',
  'Open Base': 'Bazanı aç',
  'Document Readiness': 'Sənəd hazırlığı',
  'Populate Standard Checklist': 'Standart siyahını yüklə',
  'Courses & Applications': 'Kurslar və müraciətlər',
  'Drag & drop files here, or click to browse': 'Faylları buraya sürüşdürün və ya seçin',
  'Drag cards across columns to advance stages': 'Mərhələni dəyişmək üçün kartları sürüşdürün',
  'Drop here': 'Buraya buraxın',
  Expired: 'Vaxtı bitib',
  Expires: 'Bitir',
  Replace: 'Əvəz et',
  Upload: 'Yüklə',
  Delete: 'Sil',
  'Full Tuition': 'Tam təhsil haqqı',
  Installment: 'Hissəli ödəniş',
  'Expiry Date': 'Bitmə tarixi',
  'Uploading…': 'Yüklənir…',
  files: 'fayl',
  // Backfilled Education & Application keys
  'Filter student, university…': 'Tələbə, universitet üzrə filtr…',
  'No university applications yet': 'Hələ universitet müraciəti yoxdur',
  'Shortlist a university program for a student to track deadlines, profile fit, and commissions.':
    'Son tarixləri, profil uyğunluğunu və komissiyaları izləmək üçün tələbəyə universitet proqramı əlavə edin.',
  'Fit: N/A': 'Uyğunluq: —',
  'University & Program': 'Universitet və proqram',
  Deadline: 'Son tarix',
  'Not Run': 'Yoxlanılmayıb',
  'I have manually verified official university admission requirements for this intake.':
    'Bu qəbul dövrü üzrə rəsmi universitet qəbul tələblərini əl ilə yoxladım.',
  'No courses created yet': 'Hələ kurs yaradılmayıb',
  'Add IELTS, Python / Frontend, or 1C / IFRS Accounting courses.':
    'IELTS, Python / Frontend və ya 1C / IFRS Mühasibatlıq kursları əlavə edin.',
  'No class groups scheduled': 'Hələ sinif qrupu planlaşdırılmayıb',
  'Create a cohort to assign an instructor, classroom, schedule, and students.':
    'Müəllim, otaq, cədvəl və tələbələri təyin etmək üçün qrup yaradın.',
  'Agreed Fee (optional)': 'Razılaşdırılmış haqq (istəyə bağlı)',
  'Course default': 'Kursun standart qiyməti',
  'No students enrolled in this group yet.': 'Bu qrupda hələ qeydiyyatlı tələbə yoxdur.',
  'Enroll students in this group first before taking attendance.':
    'Davamiyyət qeyd etməzdən əvvəl bu qrupa tələbə əlavə edin.',
  'Search student name, STU ref, school…': 'Tələbə adı, STU kodu, məktəb axtar…',
  'No students yet': 'Hələ tələbə yoxdur',
  'Register your first academy learner or study-abroad applicant.':
    'İlk akademiya tələbənizi və ya xaricdə təhsil müraciətçinizi qeydiyyatdan keçirin.',
  'School & GPA': 'Məktəb və GPA',
  'Intake & Subject': 'Semestr və ixtisas',
  Scores: 'Ballar',
  scores: 'bal',
  'Contact / Party': 'Əlaqə / Tərəfdaş',
  'GPA Scale': 'GPA şkalası',
  'Active enrollments': 'Aktiv qeydiyyatlar',
  'Study abroad': 'Xaricdə təhsil',
  'Drag & drop a PDF or scan directly onto any document row to store it in this student’s vault.':
    'Tələbənin sənəd bazasına əlavə etmək üçün PDF və ya skan faylını birbaşa sənəd sətrinin üzərinə sürüşdürün.',
  'No application documents in this student’s base yet.':
    'Bu tələbənin bazasında hələ müraciət sənədi yoxdur.',
  Exp: 'Bitmə',
  'Download stored file': 'Saxlanılmış faylı yüklə',
  'Drop file to attach…': 'Əlavə etmək üçün faylı buraxın…',
  'No file stored yet — drop PDF/image here': 'Hələ fayl yoxdur — PDF/şəkli buraya sürüşdürün',
  'No exam scores recorded yet (IELTS, SAT, TOEFL, DİM, YKS).':
    'Hələ imtahan balı qeyd edilməyib (IELTS, SAT, TOEFL, DİM, YKS).',
  Exam: 'İmtahan',
  Score: 'Bal',
  Sections: 'Bölmələr',
  'Valid Until': 'Etibarlıdır',
  'Max Score': 'Maks. bal',
  'No course enrollments yet.': 'Hələ kurs qeydiyyatı yoxdur.',
  'No university applications yet.': 'Hələ universitet müraciəti yoxdur.',
  'Sample EU universities loaded': 'Nümunə Avropa universitetləri yükləndi',
  'Search university or city…': 'Universitet və ya şəhər axtar…',
  'Show All Programs': 'Bütün proqramları göstər',
  'No partner universities yet': 'Hələ tərəfdaş universitet yoxdur',
  'Click "Seed Sample EU Universities" or add your agency partner universities.':
    '"Nümunə Avropa universitetlərini yüklə" düyməsini sıxın və ya tərəfdaş universitet əlavə edin.',
  University: 'Universitet',
  Location: 'Məkan',
  'QS Ranking': 'QS reytinqi',
  'Commission %': 'Komissiya %',
  Website: 'Veb-sayt',
  Visit: 'Keçid et',
  'No programs found': 'Proqram tapılmadı',
  'Add degree programs with tuition ranges and minimum IELTS/SAT requirements.':
    'Təhsil haqqı aralığı və minimum IELTS/SAT tələbləri ilə proqramlar əlavə edin.',
  Program: 'Proqram',
  'Degree & Language': 'Dərəcə və dil',
  'Annual Tuition': 'İllik təhsil haqqı',
  'Living / Month': 'Yaşayış / ay',
  City: 'Şəhər',
  'QS Rank': 'QS sırası',
  Degree: 'Dərəcə',
  'Academic Year': 'Tədris ili',
  'Tuition Min': 'Min. təhsil haqqı',
  'Tuition Max': 'Maks. təhsil haqqı',
  'Living / Mo Min': 'Min. aylıq yaşayış',
  'Living / Mo Max': 'Maks. aylıq yaşayış',
  'Admission Criteria': 'Qəbul şərtləri',
  'Add Rule': 'Qayda əlavə et',
  // Faza 0 status, confirmation dialogs & ledger keys
  'Checking…': 'Yoxlanılır…',
  Offline: 'Əlçatmaz',
  Degraded: 'Qeyri-sabit',
  'Processing…': 'İcra olunur…',
  'Confirm Action': 'Əməliyyatı təsdiqlə',
  'Issue Invoice': 'Fakturanı rəsmiləşdir',
  'Are you sure you want to issue this invoice? Once issued, it receives a sequential number and can no longer be edited.':
    'Bu fakturanı rəsmiləşdirmək istədiyinizə əminsiniz? Rəsmiləşdirildikdən sonra ardıcıl nömrə alacaq və artıq redaktə edilə bilməyəcək.',
  'Void Invoice': 'Fakturanı ləğv et',
  'Are you sure you want to void this invoice? This action cannot be undone.':
    'Bu fakturanı ləğv etmək istədiyinizə əminsiniz? Bu əməliyyat geri qaytarıla bilməz.',
  'Issue Credit Note': 'Kredit notu yarat',
  'Are you sure you want to issue a credit note for this invoice? This action cannot be undone.':
    'Bu faktura üçün kredit notu yaratmaq istədiyinizə əminsiniz? Bu əməliyyat geri qaytarıla bilməz.',
  'Post Vendor Bill': 'Təchizatçı fakturasını təsdiqlə',
  'Are you sure you want to post this vendor bill? Once posted, it cannot be edited.':
    'Bu təchizatçı fakturasını təsdiqləmək istədiyinizə əminsiniz? Təsdiqləndikdən sonra redaktə edilə bilməz.',
  'Close Fiscal Period': 'Maliyyə dövrünü bağla',
  'Are you sure you want to close this fiscal period? No further journal entries can be posted to a closed period.':
    'Bu maliyyə dövrünü bağlamaq istədiyinizə əminsiniz? Bağlanmış dövrə yeni jurnal qeydləri əlavə edilə bilməz.',
  'Close Period': 'Dövrü bağla',
  'Post Journal Entry': 'Jurnal qeydini təsdiqlə',
  'Are you sure you want to post this journal entry? Posted entries are permanent and cannot be modified.':
    'Bu jurnal qeydini təsdiqləmək istədiyinizə əminsiniz? Təsdiqlənmiş qeydlər daimidir və dəyişdirilə bilməz.',
  'Reverse Journal Entry': 'Jurnal qeydini geri çevir',
  'Are you sure you want to post a compensating reversal for this journal entry? This action cannot be undone.':
    'Bu jurnal qeydi üçün əks (storno) yazılış təsdiqləmək istədiyinizə əminsiniz? Bu əməliyyat geri qaytarıla bilməz.',
  'Deactivate User': 'İstifadəçini deaktiv et',
  'Are you sure you want to deactivate this user? They will immediately lose access to the workspace.':
    'Bu istifadəçini deaktiv etmək istədiyinizə əminsiniz? İş sahəsinə girişi dərhal dayandırılacaq.',
  'Revoke Role Assignment': 'Rol təyinatını ləğv et',
  'Are you sure you want to revoke this role assignment? The user will immediately lose the permissions granted by this role.':
    'Bu rol təyinatını ləğv etmək istədiyinizə əminsiniz? İstifadəçi bu rolun verdiyi icazələri dərhal itirəcək.',
  Revoke: 'Ləğv et',
  'Delete Attachment': 'Faylı sil',
  'Are you sure you want to permanently delete this attachment? This action cannot be undone.':
    'Bu faylı birdəfəlik silmək istədiyinizə əminsiniz? Bu əməliyyat geri qaytarıla bilməz.',
  'Delete Exam Score': 'İmtahan balını sil',
  'Are you sure you want to delete this exam score? This action cannot be undone.':
    'Bu imtahan balını silmək istədiyinizə əminsiniz? Bu əməliyyat geri qaytarıla bilməz.',
  'Delete Student Document': 'Tələbə sənədini sil',
  'Are you sure you want to delete this student document? This action cannot be undone.':
    'Bu tələbə sənədini silmək istədiyinizə əminsiniz? Bu əməliyyat geri qaytarıla bilməz.',
  'Archive Price': 'Qiyməti arxivlə',
  'Are you sure you want to archive this price entry? It will no longer apply to new documents.':
    'Bu qiymət qeydini arxivləmək istədiyinizə əminsiniz? Yeni sənədlərə artıq tətbiq edilməyəcək.',
  Archive: 'Arxivlə',
  'Reverse Stock Document': 'Anbar sənədini geri çevir',
  'Are you sure you want to reverse this stock document? Compensating stock movements will be posted and cannot be undone.':
    'Bu anbar sənədini geri çevirmək istədiyinizə əminsiniz? Əks anbar hərəkətləri yaradılacaq və bu əməliyyat geri qaytarıla bilməz.',
  Reverse: 'Geri çevir',
  Delta: 'Dəyişiklik',
  'Balance After': 'Sonrakı qalıq',
};

export function formatDateForLocale(
  raw: string | number | Date | null | undefined,
  locale: Locale,
): string {
  if (!raw) return '—';
  const date = raw instanceof Date ? raw : new Date(raw);
  if (Number.isNaN(date.getTime())) return String(raw);
  return date.toLocaleDateString(locale === 'az' ? 'az-AZ' : 'en-US');
}

export function formatDateTimeForLocale(
  raw: string | number | Date | null | undefined,
  locale: Locale,
): string {
  if (!raw) return '—';
  const date = raw instanceof Date ? raw : new Date(raw);
  if (Number.isNaN(date.getTime())) return String(raw);
  return date.toLocaleString(locale === 'az' ? 'az-AZ' : 'en-US');
}

interface I18nContextValue {
  locale: Locale;
  setLocale: (next: Locale) => void;
  t: (key: string) => string;
  formatDate: (raw: string | number | Date | null | undefined) => string;
  formatDateTime: (raw: string | number | Date | null | undefined) => string;
}

const I18nContext = createContext<I18nContextValue>({
  locale: 'en',
  setLocale: () => {},
  t: (k) => k,
  formatDate: (raw) => formatDateForLocale(raw, 'en'),
  formatDateTime: (raw) => formatDateTimeForLocale(raw, 'en'),
});

function readStoredLocale(): Locale {
  try {
    const saved = localStorage.getItem('corebase_locale');
    return saved === 'az' ? 'az' : 'en';
  } catch {
    return 'en';
  }
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(readStoredLocale);

  useEffect(() => {
    if (typeof document !== 'undefined') {
      document.documentElement.lang = locale;
    }
  }, [locale]);

  function setLocale(next: Locale) {
    try {
      localStorage.setItem('corebase_locale', next);
    } catch {
      // Ignore storage access failures
    }
    setLocaleState(next);
  }

  function t(key: string): string {
    return locale === 'az' ? (az[key] ?? key) : key;
  }

  function formatDate(raw: string | number | Date | null | undefined): string {
    return formatDateForLocale(raw, locale);
  }

  function formatDateTime(raw: string | number | Date | null | undefined): string {
    return formatDateTimeForLocale(raw, locale);
  }

  return (
    <I18nContext.Provider value={{ locale, setLocale, t, formatDate, formatDateTime }}>
      {children}
    </I18nContext.Provider>
  );
}

export function useT() {
  return useContext(I18nContext);
}
