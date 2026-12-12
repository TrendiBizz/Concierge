import {createContext, useContext} from 'react';
export type Notify = (body: string, type?: 'info' | 'error') => void;
export const NotifyContext = createContext<Notify>(() => undefined);

export function useNotify() {
  return useContext(NotifyContext);
}
