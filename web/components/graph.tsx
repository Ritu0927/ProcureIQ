"use client";
import {useEffect,useRef,useState} from "react";
import cytoscape from "cytoscape";

export type Edge = {from:string;to:string;kind:string;candidate?:boolean};
export function Graph({edges}:{edges:Edge[]}) {
  const ref=useRef<HTMLDivElement>(null);
  const [selected,setSelected]=useState("");
  useEffect(()=>{
    if(!ref.current||!edges.length)return;
    const ids=[...new Set(edges.flatMap(e=>[e.from,e.to]))];
    const graph=cytoscape({container:ref.current,elements:[
      ...ids.map(id=>({data:{id,label:id}})),
      ...edges.map((edge,i)=>({data:{id:"edge-"+i,source:edge.from,target:edge.to,label:edge.kind,candidate:edge.candidate?1:0}})),
    ],layout:{name:"breadthfirst",directed:true,padding:24,spacingFactor:1.25},wheelSensitivity:.2,
      style:[
        {selector:"node",style:{label:"data(label)","text-wrap":"wrap","text-max-width":"130px","font-size":11,"text-valign":"bottom","text-margin-y":6,"background-color":"#3879e8",width:24,height:24}},
        {selector:"edge",style:{width:2,"line-color":"#90a9d0","target-arrow-color":"#90a9d0","target-arrow-shape":"triangle","curve-style":"bezier"}},
        {selector:"edge[candidate = 1]",style:{"line-style":"dashed","line-color":"#d98b32","target-arrow-color":"#d98b32"}},
        {selector:":selected",style:{"overlay-color":"#659af4","overlay-opacity":.2}},
      ]});
    graph.on("tap","node, edge",e=>setSelected(e.target.data("label")));
    return ()=>{graph.destroy()};
  },[edges]);
  if(!edges.length)return <p className="empty">No supported relationships in this result.</p>;
  return <><div className="graph" ref={ref} aria-label="Interactive dependency graph"/><p className="meta">Solid lines indicate recorded links or explicit scenario assumptions. Dashed lines indicate candidates. Select a node or link to inspect it.</p>
    {selected&&<p role="status">{selected}</p>}<details><summary>Accessible relationship list</summary><ul>{edges.map((e,i)=><li key={i}>{e.from} → {e.to} · {e.kind}</li>)}</ul></details></>;
}
