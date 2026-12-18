import "./style.css";
export const metadata = { title: "ProcureIQ | Procurement Intelligence", description: "Public procurement analysis and evidence review" };
export default function Layout({children}:{children:React.ReactNode}) {
  return <html lang="en"><body>{children}</body></html>;
}
