import {useCallback} from 'react';
import {NotifyContext, type Notify} from './notifyContext';
import {Toaster, toast} from 'sonner';

export function NotifyProvider({children}: {children: React.ReactNode}) {
  const notify = useCallback<Notify>((body, type = 'info') => {
    if (type === 'error') {
      toast.error(body);
    } else {
      toast(body);
    }
  }, []);
  return (
    <NotifyContext.Provider value={notify}>
      {children}
      <Toaster
        position="bottom-right"
        closeButton
        richColors
        toastOptions={{className: 'c-sonner-toast'}}
      />
    </NotifyContext.Provider>
  );
}
