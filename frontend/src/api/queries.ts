import { useQuery } from '@tanstack/react-query';
import { api } from './client';

export function usePartiesLookup(enabled: boolean) {
  return useQuery({
    queryKey: ['parties', 'lookup'],
    enabled,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/parties', {
        params: { query: { limit: 100 } },
      });
      if (error) throw error;
      return data.items;
    },
  });
}

export function useCompanies(enabled: boolean) {
  return useQuery({
    queryKey: ['companies', 'switcher'],
    enabled,
    queryFn: async () => {
      const { data, error } = await api.GET('/api/v1/companies', {
        params: { query: { limit: 50 } },
      });
      if (error) throw error;
      return data.items;
    },
  });
}
