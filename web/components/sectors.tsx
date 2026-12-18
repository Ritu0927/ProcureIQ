"use client";
import {type ReactNode,useState} from "react";
import {FilterPicker,FilterOption} from "./filter-picker";
import {Status,useData} from "./shared";

function uniqueOptions(rows:FilterOption[]) {
  return [...new Map(rows.map(row=>[row.key,row])).values()].sort((a,b)=>a.name.localeCompare(b.name));
}

export function SectorFields({advanced,initialSector="",initialSubsector="",primaryFields}:{
  advanced?:boolean;initialSector?:string;initialSubsector?:string;primaryFields?:ReactNode;
}) {
  const catalog=useData<{classifications:{sector:string;sector_name:string;subsector:string;subsector_name:string}[]}>("sectors");
  const [sector,setSector]=useState(initialSector);
  const [subsector,setSubsector]=useState(initialSubsector);
  const rows=(catalog.data?.classifications??[]).filter(row=>!row.sector.startsWith("source:"));
  const sectors=uniqueOptions(rows.map(row=>({key:row.sector,name:row.sector_name,group:"Sectors"})));
  const subsectors=uniqueOptions(rows.filter(row=>row.sector===sector&&!row.subsector.startsWith("source:"))
    .map(row=>({key:row.subsector,name:row.subsector_name,group:"Subsectors"})));
  return <div className="sector-controls">
    <div className="sector-selectors">
      <FilterPicker name="sector" label="Sector" options={sectors} value={sector}
        onChange={key=>{setSector(key);setSubsector("");}}/>
      {primaryFields}
      {advanced!==false?<FilterPicker name="subsector" label="Subsector" options={subsectors} value={subsector}
        onChange={setSubsector} disabled={!sector}/>:<input type="hidden" name="subsector" value={subsector}/>}
    </div>
    <Status loading={catalog.loading} error={catalog.error}/>
  </div>;
}

export function readSector(form:FormData) {
  return {sector:String(form.get("sector")||"")||undefined,
    subsector:String(form.get("subsector")||"")||undefined};
}
