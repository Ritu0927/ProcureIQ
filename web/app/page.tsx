"use client";
import {Copilot} from "../components/copilot";
import {MouseEvent,useEffect,useState} from "react";
import {BookOpen,Bot,BriefcaseBusiness,ChevronRight,CircleHelp,Database,FileText,LayoutDashboard,Menu,Search,SlidersHorizontal} from "lucide-react";
import {Dashboard} from "../components/dashboard";
import {TransparencyPage} from "../components/evidence-pages";
import {Documents} from "../components/document-library";
import {FeedbackDialog,Registry} from "../components/feedback";
import {Detective,Planning} from "../components/workflows";
import {Attention} from "../components/attention";
import {Twin} from "../components/twin";
import {Finding,Health} from "../components/data";
import {CopilotHandoff,evidenceKeys,portfolioQuery,portfolioScope,recalledEvidence,rememberEvidence,writePortfolioScope} from "../components/context";
import {useData} from "../components/shared";

const workspaces = [
  {id:"overview", title:"Portfolio Overview", icon:LayoutDashboard, tabs:[
    {id:"overview", title:"Summary"}, {id:"attention", title:"Review Queue"},
  ]},
  {id:"copilot", title:"Procurement Copilot", icon:Bot, tabs:[]},
  {id:"detective", title:"Project Investigation", icon:Search, tabs:[]},
  {id:"planning", title:"Planning & Risk", icon:BriefcaseBusiness, tabs:[
    {id:"planning", title:"Preventive Review"}, {id:"twin", title:"Scenario Simulation"},
  ]},
  {id:"documents", title:"Document Library", icon:FileText, tabs:[]},
] as const;

const secondary = [
  {id:"registry", title:"Review History", icon:BookOpen, tabs:[]},
  {id:"transparency", title:"About & Transparency", icon:CircleHelp, tabs:[]},
] as const;
const destinations = [...workspaces,...secondary];

function readView(params:URLSearchParams) {
  const view = params.get("view") ?? "overview";
  if(view==="compare") return "documents";
  if(view==="reliability") return "transparency";
  return destinations.some(destination=>destination.id===view || destination.tabs.some(tab=>tab.id===view)) ? view : "overview";
}

function destinationUrl(search:string, view:string, project?:string, contract?:string, source?:Record<string,string>) {
  const params=new URLSearchParams(search);
  if(project===undefined && (view==="overview"||view==="attention")) project="";
  const isLibrary=(destination:string)=>destination==="documents";
  if(project!==undefined||!isLibrary(view)||!isLibrary(readView(params))){
    for(const key of evidenceKeys) params.delete(key);
  }
  if(source) for(const [key,value] of Object.entries(source)) if(value) params.set(key,value);
  if(view==="overview"||view==="reports") params.delete("view");
  if(view==="reports") params.set("briefing","project");
  else params.delete("briefing");
  if(view!=="overview"&&view!=="reports") params.set("view",view);
  params.delete("tab");
  if(project!==undefined) {
    if(project) params.set("project",project);
    else params.delete("project");
    if(project&&contract) params.set("contract",contract);
    else params.delete("contract");
  }
  return params.size ? "?"+params.toString() : "/";
}

export default function Workspace() {
  const [search,setSearch]=useState(""),[menu,setMenu]=useState(false);
  const [feedback,setFeedback]=useState<{finding:Finding;advisory:boolean;documentFeedback?:boolean;packageContext?:Record<string,unknown>}|null>(null);
  const [reviewPackage,setReviewPackage]=useState<Record<string,unknown>|null>(null);
  const [handoff,setHandoff]=useState<CopilotHandoff|null>(null);
  useEffect(()=>{
    function onLocation(){setSearch(location.search);setMenu(false);setFeedback(null);setHandoff(null)}
    onLocation();window.addEventListener("popstate",onLocation);return ()=>window.removeEventListener("popstate",onLocation);
  },[]);
  const health=useData<Health>("health",4000);
  const params=new URLSearchParams(search);
  const view=readView(params);
  const project=params.get("project")??"";
  const contract=project ? params.get("contract")??"" : "";
  const scope=portfolioScope(params);
  const scopeKey=portfolioQuery(scope);
  const recordKey=JSON.stringify([project,contract]);
  const refs=Object.fromEntries(evidenceKeys.map(key=>[key,params.get(key)??""]));
  const evidence=recalledEvidence(params,project);
  const current=destinations.find(destination=>destination.id===view || destination.tabs.some(tab=>tab.id===view))!;
  function updateLocation(url:string){
    if(new URL(url,location.href).href!==location.href) window.history.pushState(null,"",url);
    setSearch(location.search);
  }
  function navigate(next:string,nextProject?:string,nextContract?:string,source?:Finding){
    updateLocation(destinationUrl(location.search,next,nextProject,nextContract,source?rememberEvidence(source):undefined));
    setMenu(false);setFeedback(null);setHandoff(null);
    window.scrollTo(0,0);
    if(menu) document.getElementById("main")?.focus({preventScroll:true});
  }
  function applyScope(value:string){
    const next=new URLSearchParams(location.search);
    writePortfolioScope(next,value);
    updateLocation(next.size?"?"+next.toString():"/");
  }
  function openEvidence(item:Finding){
    navigate("documents",item.evidence.project_id??"",item.evidence.contract_id??undefined,item);
  }
  function follow(event:MouseEvent<HTMLAnchorElement>,next:string){
    if(event.metaKey||event.ctrlKey||event.shiftKey||event.altKey||event.button!==0) return;
    event.preventDefault();navigate(next);
  }
  function askCopilot(context:CopilotHandoff){
    navigate("copilot",context.project??"",context.contract);
    setHandoff(context);
  }
  const screens:Record<string,React.ReactNode>={
    overview:<Dashboard onAsk={()=>navigate("copilot","")} key={scopeKey} onScopeChange={applyScope} scope={scope}
      briefingProject={(params.get("view")==="reports"||params.get("briefing")==="project")?project:undefined}/>,
    attention:<Attention onAsk={askCopilot} key={scopeKey} scope={scope} navigate={navigate} onOpenEvidence={openEvidence}/>,
    copilot:<Copilot handoff={handoff} portfolioScope={scope} health={health.data} onFeedback={finding=>setFeedback({finding,advisory:false})} initial={project} initialContract={contract} navigate={navigate} onOpenEvidence={openEvidence}/>,
    detective:<Detective onAsk={askCopilot} initial={project} initialContract={contract} onFeedback={finding=>setFeedback({finding,advisory:false})} navigate={navigate} onOpenEvidence={openEvidence}/>,
    planning:<Planning onPackage={setReviewPackage} onAsk={askCopilot} onFeedback={(finding,packageContext)=>setFeedback({finding,advisory:true,packageContext})}/>,twin:<Twin reviewPackage={reviewPackage} onAsk={askCopilot}/>,
    registry:<Registry localReview={health.data?.local_review===true} onAsk={askCopilot} enabled={health.data?.registry_writes===true} navigate={navigate}/>,
    transparency:<TransparencyPage key={scopeKey} health={health.data} portfolioScope={scopeKey}/>,
  };
  const screen=view==="documents"
    ? <Documents onAsk={askCopilot} key={recordKey+JSON.stringify(refs)} health={health.data} onUse={finding=>setFeedback({finding,advisory:false,documentFeedback:true})}
        project={project} contract={contract} refs={refs} selectedEvidence={evidence} navigate={navigate}/>
    : screens[view];
  function workspaceLink({id,title,icon:Icon}:typeof destinations[number]){
    return <a key={id} href={destinationUrl(search,id)} aria-current={current.id===id?"page":undefined} onClick={event=>follow(event,id)}>
      <Icon size={17}/><span>{title}</span>{current.id===id&&<ChevronRight size={15} className="nav-arrow"/>}
    </a>;
  }
  return <div className="shell" onKeyDown={event=>{
    if(menu&&event.key==="Escape"){setMenu(false);document.getElementById("workspace-menu-toggle")?.focus()}
  }}>
    <a className="skip" href="#main">Skip to content</a>
    <aside id="workspace-sidebar" className={"sidebar "+(menu?"opened":"")}>
      <button className="brand" onClick={()=>navigate("overview")}><span className="brand-icon"><SlidersHorizontal size={22}/></span><span><strong>Procure<span>IQ</span></strong><small>Procurement intelligence</small></span></button>
      <nav className="nav-group" aria-label="Workspaces">{workspaces.map(workspaceLink)}</nav>
      <nav className="nav-group secondary-navigation" aria-label="Secondary navigation">{secondary.filter(item=>item.id!=="transparency").map(workspaceLink)}</nav>
      <div className="side-footer"><Database size={16}/><div><strong>Public data workspace</strong><small>Independent assessment prototype</small></div></div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="crumb"><button id="workspace-menu-toggle" className="menu-toggle secondary" aria-label="Toggle menu" aria-controls="workspace-sidebar" aria-expanded={menu} onClick={()=>setMenu(!menu)}><Menu size={19}/></button><span>Workspace</span><ChevronRight size={14}/><strong>{current.title}</strong></div>
        <div className="top-actions"><button className="global-search" onClick={()=>navigate("detective")}><Search size={15}/>Search records</button>
        <span className="connection" title={health.data?.analytics}><span className={"connection-dot "+(health.error||health.data?.status==="unavailable"||health.data?.analytics.includes("failed")||health.data?.analytics.includes("rejected")?"bad":"")}/>{health.error?"API unavailable":health.data?.analytics??"Connecting"}</span></div>
      </header>
      <main id="main" className="content" tabIndex={-1}>
        {health.data?.dataset==="Synthetic demo"&&<p className="meta"><strong>Synthetic demo</strong> · Fictional projects, awards and documents</p>}
        {current.tabs.length>0&&<nav className="workspace-tabs print-hide" aria-label={current.title+" views"}>
          {current.tabs.map(tab=><a key={tab.id} href={destinationUrl(search,tab.id)} aria-current={view===tab.id?"page":undefined}
            onClick={event=>follow(event,tab.id)}>{tab.title}</a>)}
        </nav>}
        {screen}
        {feedback&&<FeedbackDialog {...feedback} localReview={health.data?.local_review===true} enabled={health.data?.registry_writes===true} onClose={()=>setFeedback(null)}/>}
      </main>
    </div>
  </div>;
}
