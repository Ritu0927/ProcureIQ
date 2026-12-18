"use client";
import {useEffect,useRef,useState} from "react";
import cytoscape from "cytoscape";

export type Edge = {from:string;to:string;kind:string;candidate?:boolean};
export function Graph({edges,schedule=false}:{edges:Edge[];schedule?:boolean}) {
  const ref=useRef<HTMLDivElement>(null);
  const [selected,setSelected]=useState("");
  const nodes=new Set(edges.flatMap(edge=>[edge.from,edge.to]));
  const simpleChain=nodes.size<=4&&edges.length===nodes.size-1&&
    new Set(edges.map(edge=>edge.from)).size===edges.length&&
    new Set(edges.map(edge=>edge.to)).size===edges.length;
  useEffect(()=>{
    if(!ref.current||!edges.length)return;
    const container=ref.current;
    const layout=():cytoscape.BreadthFirstLayoutOptions=>{
      const horizontal=schedule&&simpleChain&&container.clientWidth>=620;
      return {
        name:"breadthfirst",directed:true,padding:schedule?12:24,spacingFactor:schedule?1.12:1.25,
        ...(schedule?{direction:horizontal?"rightward":"downward",nodeDimensionsIncludeLabels:true}:{}),
        // Cytoscape rotates and scales by the layout box aspect ratio. Use a square
        // model-space box for short horizontal chains so the fit keeps labels readable.
        ...(horizontal?{boundingBox:{x1:0,y1:0,w:540,h:540}}:{}),
      };
    };
    const ids=[...new Set(edges.flatMap(e=>[e.from,e.to]))];
    const nodeIds=new Map(ids.map((id,index)=>[id,schedule?`milestone-${index}`:id]));
    const graph=cytoscape({container,elements:[
      ...ids.map(id=>({data:{id:nodeIds.get(id),label:id}})),
      ...edges.map((edge,i)=>({data:{id:"edge-"+i,source:nodeIds.get(edge.from),target:nodeIds.get(edge.to),label:edge.kind,candidate:edge.candidate?1:0}})),
    ],layout:layout(),wheelSensitivity:.2,
      style:[
        {selector:"node",style:{label:"data(label)","text-wrap":"wrap","text-max-width":"130px","font-size":11,"text-valign":"bottom","text-margin-y":6,"background-color":"#3879e8",width:24,height:24}},
        {selector:"edge",style:{width:2,"line-color":"#90a9d0","target-arrow-color":"#90a9d0","target-arrow-shape":"triangle","curve-style":"bezier"}},
        {selector:"edge[candidate = 1]",style:{"line-style":"dashed","line-color":"#d98b32","target-arrow-color":"#d98b32"}},
        {selector:":selected",style:{"overlay-color":"#659af4","overlay-opacity":.2}},
      ]});
    if(schedule){
      graph.style()
        .selector("node").style({shape:"round-rectangle",width:120,height:44,color:"#fff",
          "font-size":13,"font-weight":600,label:"data(label)","text-valign":"center",
          "text-margin-y":0,"text-halign":"center","text-max-width":"108px","background-color":"#264e84"})
        .selector("edge").style({"line-color":"#526b8a","target-arrow-color":"#526b8a","arrow-scale":1.35}).update();
      graph.layout(layout()).run();
    }
    graph.on("tap","node, edge",e=>setSelected(e.target.data("label")));
    let graphWidth=container.clientWidth;
    const observer=schedule?new ResizeObserver(()=>{
      if(graphWidth===container.clientWidth)return;
      graphWidth=container.clientWidth;
      graph.resize();
      graph.layout(layout()).run();
    }):null;
    observer?.observe(container);
    return ()=>{observer?.disconnect();graph.destroy();};
  },[edges,schedule,simpleChain]);
  if(!edges.length)return <p className="empty">{schedule?"This plan has no milestone dependencies.":"No supported relationships in this result."}</p>;
  return <><div className={schedule?`graph twin-graph${simpleChain?" twin-graph-chain":""}`:"graph"}
      style={schedule?{minHeight:Math.min(510,Math.max(155,60+nodes.size*54))}:undefined} ref={ref} aria-label="Interactive dependency graph"/><p className="meta">{schedule?"Arrows show assumed dependencies. Select a link to see its waiting days.":"Solid lines indicate recorded links or explicit scenario assumptions. Dashed lines indicate candidates. Select a node or link to inspect it."}</p>
    {selected&&<p role="status">{selected}</p>}<details><summary>Accessible relationship list</summary><ul>{edges.map((e,i)=><li key={i}>{e.from} → {e.to} · {e.kind}</li>)}</ul></details></>;
}
