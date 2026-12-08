"use client";
import {useEffect,useState} from "react";
import {Activity,BarChart3,BookOpen,Bot,BriefcaseBusiness,ChevronRight,CircleHelp,Database,FileText,GitBranch,LayoutDashboard,Menu,Search,ShieldCheck,SlidersHorizontal} from "lucide-react";
import {Dashboard} from "../components/dashboard";
import {Documents,Quality,Registry,TransparencyPage} from "../components/evidence-pages";
import {Attention,Copilot,Detective,Planning,Reports} from "../components/workflows";
import {Twin} from "../components/twin";
import {Finding,Health} from "../components/data";
import {useData} from "../components/shared";

const navigation=[
  {title:"Overview",items:[["overview","Command center",LayoutDashboard],["attention","Management attention",Activity],["reports","Management reports",BarChart3]]},
  {title:"Intelligence",items:[["copilot","Procurement Copilot",Bot],["detective","Procurement Detective",Search],["planning","Planning & prevention",BriefcaseBusiness],["twin","Digital Twin",GitBranch]]},
  {title:"Evidence & governance",items:[["documents","Document intelligence",FileText],["quality","Data quality",ShieldCheck],["registry","Institutional learning",BookOpen],["transparency","System transparency",CircleHelp]]},
] as const;
export default function Workspace() {
  const [view,setView]=useState("overview"),[project,setProject]=useState(""),[menu,setMenu]=useState(false);
  const [selected,setSelected]=useState<Finding|null>(null);
  useEffect(()=>{
    function onLocation(){const params=new URLSearchParams(location.search);setView(params.get("view")??"overview");setProject(params.get("project")??"")}
    onLocation();window.addEventListener("popstate",onLocation);return ()=>window.removeEventListener("popstate",onLocation);
  },[]);
  const health=useData<Health>("health",4000);
  function navigate(next:string,nextProject=""){
    setView(next);setProject(nextProject);setMenu(false);
    const p=new URLSearchParams();if(next!=="overview")p.set("view",next);if(nextProject)p.set("project",nextProject);
    window.history.pushState(null,"",p.size?"?"+p.toString():"/");
    window.scrollTo(0,0);
  }
  function bookmark(f:Finding){setSelected(f);navigate("registry")}
  const current=navigation.map(group=>group.items.find(([id])=>id===view)).find(Boolean);
  const screens:Record<string,React.ReactNode>={
    overview:<Dashboard navigate={navigate}/>,attention:<Attention/>,reports:<Reports/>,
    copilot:<Copilot health={health.data} onUse={bookmark}/>,detective:<Detective key={project} initial={project} onUse={bookmark}/>,
    planning:<Planning onUse={bookmark}/>,twin:<Twin/>,documents:<Documents health={health.data} onUse={bookmark}/>,
    quality:<Quality/>,registry:<Registry health={health.data} selected={selected} navigate={navigate}/>,
    transparency:<TransparencyPage health={health.data}/>,
  };
  return <div className="shell">
    <a className="skip" href="#main">Skip to content</a>
    <aside className={"sidebar "+(menu?"opened":"")}>
      <button className="brand" onClick={()=>navigate("overview")}><span className="brand-icon"><SlidersHorizontal size={22}/></span><span><strong>Procure<span>IQ</span></strong><small>Procurement intelligence</small></span></button>
      <nav aria-label="Workspace navigation">
      {navigation.map(group=><div className="nav-group" key={group.title}><p>{group.title}</p>
        {group.items.map(([id,name,Icon])=><button key={id} aria-current={current?.[0]===id?"page":undefined} onClick={()=>navigate(id)}><Icon size={17}/><span>{name}</span>{view===id&&<ChevronRight size={15} className="nav-arrow"/>}</button>)}
      </div>)}</nav>
      <div className="side-footer"><Database size={16}/><div><strong>Procurement workspace</strong><small>Independent procurement prototype</small></div></div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="crumb"><button className="menu-toggle secondary" aria-label="Toggle menu" onClick={()=>setMenu(!menu)}><Menu size={19}/></button><span>Workspace</span><ChevronRight size={14}/><strong>{current?.[1]??"Command center"}</strong></div>
        <div className="top-actions"><button className="global-search" onClick={()=>navigate("detective")}><Search size={15}/>Search records</button>
        <span className="connection" title={health.data?.analytics}><span className={"connection-dot "+(health.error||health.data?.status==="unavailable"||health.data?.analytics.includes("failed")||health.data?.analytics.includes("rejected")?"bad":"")}/>{health.error?"API unavailable":health.data?.analytics??"Connecting"}</span></div>
      </header>
      <main id="main" className="content"><p className="meta"><strong>Synthetic demo</strong> · Projects, awards and document excerpts in this workspace are fictional.</p>{screens[view]??screens.overview}</main>
    </div>
  </div>;
}
