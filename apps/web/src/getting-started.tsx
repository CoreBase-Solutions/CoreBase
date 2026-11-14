import { useEffect, useState } from 'react';
import { useLanguage } from './language';

const lessons = {
  fleet: {
    title: 'Fleet',
    path: '/app/fleet',
    en: [
      'Track a vehicle’s mileage',
      'Open the practice delivery van and record a new odometer reading higher than the current value.',
      'The vehicle shows the current reading and its history. Try searching Vehicles for Aylin, the practice van’s driver.',
    ],
    az: [
      'Nəqliyyat vasitəsinin yürüşünü izləyin',
      'Məşq üçün çatdırılma avtomobilini açın və mövcud göstəricidən yüksək yürüş göstəricisini qeyd edin.',
      'Nəqliyyat vasitəsinin cari göstəricisinə və yürüş tarixçəsinə baxın. Məşq avtomobilini tapmaq üçün Nəqliyyat vasitələri bölməsində “Aylin” yazıb axtarın.',
    ],
  },
  maintenance: {
    title: 'Maintenance',
    path: '/app/maintenance',
    en: [
      'Report and repair a problem',
      'Open the practice printer request. Choose Start repair when work begins. Choose Mark repaired after checking that the printer works.',
      'In Equipment, search for Dispatch bench to find the practice printer. Use Edit equipment if it moves to a new location.',
    ],
    az: [
      'Nasazlığı bildirin və təmir edin',
      'Printer üçün məşq müraciətini açın. İşə başlayanda Təmirə başla düyməsini seçin. Printeri yoxladıqdan sonra təmirin bitdiyini qeyd edin.',
      'Məşq printerini tapmaq üçün Avadanlıq bölməsində Dispatch bench yazıb axtarın. Printerin yeri dəyişərsə, Avadanlığı redaktə et düyməsini seçin.',
    ],
  },
  crm: {
    title: 'CRM',
    path: '/app/crm/Deals%20%2F%20Pipeline',
    en: [
      'Track a potential sale',
      'Open Deals / Pipeline and select the practice deal. Review the customer and next action, then move the deal to its next stage when you have made progress.',
      'A deal tracks a conversation with a customer. Use Sales when you are ready to make a price offer.',
    ],
    az: [
      'Satış imkanını izləyin',
      'Satış imkanları bölməsində məşq qeydini açın. Müştərini və növbəti addımı nəzərdən keçirin. İrəliləyiş olduqda imkanı növbəti mərhələyə keçirin.',
      'Satış imkanı müştəri ilə danışıqları izləyir. Qiymət təklifi vermək üçün Satış moduluna keçin.',
    ],
  },
  sales: {
    title: 'Sales',
    path: '/app/sales/Quotes',
    en: [
      'Offer a price and confirm a sale',
      'Open Quotations and choose the practice quotation. Check the customer, items and total. Use Create draft order, choose the company, then open the draft and confirm it.',
      'A quotation is a price offer. The confirmed order records the sale. Use Ship from stock only when the goods actually leave.',
    ],
    az: [
      'Qiymət təklif edin və satışı təsdiqləyin',
      'Qiymət təklifləri bölməsində məşq təklifini açın. Müştərini, məhsulları və yekun məbləği yoxlayın. Sifariş qaralaması yaradın, şirkəti seçin və sifarişi təsdiqləyin.',
      'Qiymət təklifi müştəriyə təqdim olunan qiymətdir. Təsdiqlənmiş sifariş satışı qeydə alır. Mallar həqiqətən çıxanda Anbardan göndər düyməsini seçin.',
    ],
  },
  purchase: {
    title: 'Purchase',
    path: '/app/purchase',
    en: [
      'Order supplies and receive them',
      'Open Orders and choose the practice order. Review the supplier and items, then confirm it. When the goods arrive, use Record receipt, then Add to stock to put them in a warehouse.',
      'For a supplier price first, start in Requests for quotation. A confirmed order alone does not change stock.',
    ],
    az: [
      'Mal sifariş edin və qəbul edin',
      'Sifarişlər bölməsində məşq sifarişini açın. Təchizatçını və məhsulları yoxlayıb sifarişi təsdiqləyin. Mallar gələndə qəbulu qeydə alın, sonra malları anbara əlavə edin.',
      'Əvvəlcə təchizatçıdan qiymət almaq üçün Qiymət sorğuları bölməsinə keçin. Sifarişin təsdiqlənməsi anbar qalığını dəyişmir.',
    ],
  },
  inventory: {
    title: 'Inventory',
    path: '/app/inventory/Stock/by-product',
    en: [
      'Find stock and see what changed',
      'Choose a practice product in Stock. Select the warehouse row to see receipts, shipments, transfers and count adjustments. Filter by date or movement type.',
      'To move stock between warehouses, use Transfers. To correct a physical count, use Counts and enter the quantity you actually found.',
    ],
    az: [
      'Anbar qalığını və dəyişiklikləri tapın',
      'Anbar qalığı bölməsində məşq məhsulunu seçin. Qəbulları, göndərişləri, köçürmələri və sayım düzəlişlərini görmək üçün anbar sətrini açın. Tarixə və ya hərəkətin növünə görə süzün.',
      'Məhsulu anbarlar arasında daşımaq üçün Köçürmələrdən istifadə edin. Fiziki sayımı düzəltmək üçün Sayımlar bölməsində faktiki miqdarı daxil edin.',
    ],
  },
  accounting: {
    title: 'Accounting',
    path: '/app/accounting/Entries',
    en: [
      'Record a balanced journal entry',
      'Open Entries and review the practice draft. A simple entry has one debit and one credit for the same amount. A separate reviewer posts it in an open period.',
      'Use Balances to inspect posted amounts. Purchase receipts and Sales orders are separate from manual journal entries.',
    ],
    az: [
      'Balanslaşdırılmış jurnal yazılışını qeydə alın',
      'Mühasibat yazılışları bölməsində məşq qaralamasına baxın. Sadə yazılışda debet və kredit məbləğləri bərabər olur. Başqa bir səlahiyyətli istifadəçi yazılışı açıq dövrdə uçota alır.',
      'Uçota alınmış məbləğləri Qalıqlar bölməsində yoxlayın. Satınalma qəbulları və satış sifarişləri əl ilə yaradılan jurnal yazılışlarından ayrıdır.',
    ],
  },
  projects: {
    title: 'Projects & Tasks',
    path: '/app/projects',
    en: [
      'Turn work into a task',
      'Open the practice project, then switch to Board. Open a task, review its owner and due date, and move it forward when the work changes.',
      'Use My tasks to focus on your own assignments. Give each task one clear next action.',
    ],
    az: [
      'İşi tapşırığa çevirin',
      'Məşq layihəsini açın və Lövhə bölməsinə keçin. Tapşırığı açıb məsul şəxsi və son tarixi yoxlayın. İş irəlilədikcə tapşırığın mərhələsini dəyişin.',
      'Sizə həvalə olunan işlərə baxmaq üçün Tapşırıqlarım bölməsini seçin. Hər tapşırıq üçün bir aydın növbəti addım yazın.',
    ],
  },
} satisfies Record<string, { title: string; path: string; en: string[]; az: string[] }>;

function lessonFor(module: string) {
  return Object.hasOwn(lessons, module) ? lessons[module as keyof typeof lessons] : undefined;
}

export function ModuleFirstSteps({ module }: { module: string }) {
  const { language, t } = useLanguage();
  const lesson = lessonFor(module);
  if (!lesson) return null;
  const [title, step, result] = lesson[language];
  return (
    <details className="module-first-steps">
      <summary>{t('What to do first')}</summary>
      <p>
        <strong>{title}</strong>
      </p>
      <p>{step}</p>
      <p className="muted">{result}</p>
    </details>
  );
}

export function BeginnerGuide({ modules }: { modules: string[] }) {
  const { language, t } = useLanguage();
  const available = Object.keys(lessons).filter((id) => modules.includes(id));
  const [completed, setCompleted] = useState<string[]>(() => {
    try {
      const stored: unknown = JSON.parse(
        localStorage.getItem('corebase.practice-progress') ?? '[]',
      );
      return Array.isArray(stored) ? Object.keys(lessons).filter((id) => stored.includes(id)) : [];
    } catch {
      return [];
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem('corebase.practice-progress', JSON.stringify(completed));
    } catch {
      // A private browser can still track progress until the page is closed.
    }
  }, [completed]);
  return (
    <div className="beginner-guide">
      <p>
        {language === 'az'
          ? 'Bir iş axını seçin və onu məşq məlumatları ilə addım-addım sınayın.'
          : 'Choose one workflow and try it step by step in the practice workspace.'}
      </p>
      <p role="status">
        {t('Exercises completed')} {completed.filter((id) => available.includes(id)).length}/
        {available.length}
      </p>
      {Object.entries(lessons).map(([id, lesson]) => {
        const [title, step, result] = lesson[language];
        return (
          <section className="card panel" key={id}>
            <h2>{t(lesson.title)}</h2>
            <p>
              <strong>{title}</strong>
            </p>
            <p>{step}</p>
            <p className="muted">{result}</p>
            {modules.includes(id) && (
              <>
                <a href={lesson.path}>{t('Open module')}</a>
                <label className="beginner-completion">
                  <input
                    type="checkbox"
                    checked={completed.includes(id)}
                    onChange={(event) => {
                      const checked = event.target.checked;
                      setCompleted((previous) =>
                        checked ? [...previous, id] : previous.filter((item) => item !== id),
                      );
                    }}
                  />
                  {t('I finished this exercise')}
                </label>
              </>
            )}
          </section>
        );
      })}
    </div>
  );
}
