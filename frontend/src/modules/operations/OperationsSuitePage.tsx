import { FixedAssetsPage } from './FixedAssetsPage';
import { MrpPage } from './MrpPage';
import { PosEkassaPage } from './PosEkassaPage';
import { WmsLandedCostPage } from './WmsLandedCostPage';

export { FixedAssetsPage, MrpPage, PosEkassaPage, WmsLandedCostPage };

export type OperationsSection = 'assets' | 'pos' | 'wms' | 'mrp';

export function OperationsSuitePage({
  section,
  permissions,
  activeCompanyId,
}: {
  section: OperationsSection;
  permissions: string[];
  activeCompanyId: string | null;
}) {
  switch (section) {
    case 'assets':
      return <FixedAssetsPage permissions={permissions} activeCompanyId={activeCompanyId} />;
    case 'pos':
      return <PosEkassaPage permissions={permissions} activeCompanyId={activeCompanyId} />;
    case 'wms':
      return <WmsLandedCostPage permissions={permissions} activeCompanyId={activeCompanyId} />;
    case 'mrp':
      return <MrpPage permissions={permissions} activeCompanyId={activeCompanyId} />;
  }
}
