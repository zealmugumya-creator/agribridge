import React from 'react';
const Ctx = React.createContext<{ guest: boolean; setGuest: (v: boolean) => void }>({ guest: false, setGuest: () => {} });
export const GuestProvider = ({ children }: { children: React.ReactNode }) => {
  const [guest, setGuest] = React.useState(false);
  return <Ctx.Provider value={{ guest, setGuest }}>{children}</Ctx.Provider>;
};
export const useGuest = () => React.useContext(Ctx);
