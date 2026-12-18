"use client";
import {type ReactNode,useEffect,useState} from "react";
import {FilterPicker} from "./filter-picker";

export type GeographyCatalog = {
  award_series?:string;
  fiscal_years:number[];
  geography_options: {
    key: string;
    label: string;
    kind: "country" | "region" | "multi-country" | "historical" | "unknown";
    regions: string[];
    source_keys: string[];
  }[];
  region_labels: Record<string, string>;
};

const areaGroups = {
  region: "Regional and global records",
  "multi-country": "Multi-country entities",
  historical: "Historical entities",
  unknown: "Unmapped or missing",
};

export function GeographyFields({catalog, advanced, initialRegion="", initialCountry="", children, renderAdvanced}: {catalog: GeographyCatalog | null; advanced?: boolean; initialRegion?: string; initialCountry?: string; children?:ReactNode; renderAdvanced?:(scopePicker:ReactNode)=>ReactNode}) {
  const [region, setRegion] = useState(initialRegion.toLowerCase().trim());
  const [selection, setSelection] = useState(initialCountry);
  useEffect(()=>{
    if(!catalog) return;
    const nextRegion=region&&catalog.region_labels[region]?region:"";
    if(nextRegion!==region) setRegion(nextRegion);
    if(selection&&!catalog.geography_options.some(item=>
      (item.key===selection||item.source_keys.includes(selection))&&(!nextRegion||item.regions.includes(nextRegion))
    )) setSelection("");
  },[catalog,region,selection]);
  const regions = Object.entries(catalog?.region_labels ?? {})
    .map(([key, name])=>({key, name, group:"Reporting regions"})).sort((a,b)=>a.name.localeCompare(b.name));
  const available = (catalog?.geography_options ?? [])
    .filter(item => !region || item.regions.includes(region));
  const countryOptions = available.filter(item=>item.kind==="country")
    .map(item=>({key:item.key,name:item.label,group:"Countries and economies"}))
    .sort((a,b)=>a.name.localeCompare(b.name));
  const scopeOptions = (Object.keys(areaGroups) as (keyof typeof areaGroups)[]).flatMap(kind =>
    available.filter(item=>item.kind===kind).map(item=>({key:item.key,name:item.label,group:areaGroups[kind]}))
      .sort((a,b)=>a.name.localeCompare(b.name)));
  const scope = scopeOptions.find(item=>item.key===selection);
  const noCountries = Boolean(catalog&&region&&catalog.region_labels[region]&&!countryOptions.length);

  const scopePicker = <FilterPicker name="geographic_scope" label="Geographic Scope" options={scopeOptions}
    value={scope?.key ?? ""} onChange={setSelection} searchName="geographic scopes" allLabel="All geographic scopes"/>;

  return <>
    <FilterPicker name="region" label="Region" options={regions} value={region}
      onChange={next=>{
        setRegion(next);
        if (next && !catalog?.geography_options.some(item=>item.key===selection && item.regions.includes(next))) setSelection("");
      }}/>
    <FilterPicker name="country" label="Country" options={countryOptions} value={scope ? "" : selection}
      onChange={setSelection} searchName="countries" allLabel="All countries and economies"
      disabled={noCountries} disabledLabel="No countries reported for this region"/>
    {children}
    {renderAdvanced ? renderAdvanced(scopePicker) : advanced === undefined
      ? <details className="geographic-scope-advanced">
          <summary>Advanced Filters{scope ? ` · ${scope.name}` : ""}</summary>
          {scopePicker}
        </details>
      : advanced
        ? <div className="geographic-scope-advanced">{scopePicker}</div>
        : <input type="hidden" name="geographic_scope" value={scope?.key ?? ""}/>}
  </>;
}

export function readGeography(form: FormData) {
  return {
    region: String(form.get("region") || "") || undefined,
    country_key: String(form.get("country") || form.get("geographic_scope") || "") || undefined,
  };
}
