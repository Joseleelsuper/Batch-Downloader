import { useSearchParams } from 'react-router-dom';
import { ALL_OPERATING_SYSTEMS } from '../../catalogFilters';
import type { OperatingSystem } from '../../types/catalog';

export function useBundlePlatform() {
  const [params, setParams] = useSearchParams();
  const operatingSystem = ALL_OPERATING_SYSTEMS.find((os) => os === params.get('os'));

  function setOperatingSystem(os: OperatingSystem) {
    const next = new URLSearchParams(params);
    next.set('os', os);
    setParams(next, { replace: true });
  }

  return { operatingSystem, setOperatingSystem, params };
}
