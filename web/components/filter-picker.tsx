"use client";
import {useEffect, useId, useRef, useState} from "react";
import {ChevronDown} from "lucide-react";

export type FilterOption = {key: string; name: string; group: string};
const normalize = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();

export function FilterPicker({name, label, options, value, onChange, disabled = false, disabledLabel="Select a sector first", allLabel, searchName, allowClear=true}: {
  name: string; label: string; options: FilterOption[]; value: string; allLabel?: string; searchName?: string; disabledLabel?: string; allowClear?: boolean;
  onChange: (value: string) => void; disabled?: boolean;
}) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const container = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const selected = options.find(option => option.key === value);
  const visible = options.filter(option => normalize(search).split(/\s+/).every(word => normalize(option.name).includes(word)));
  const groups = [...new Set(visible.map(option => option.group))];
  const searchLabel = searchName ?? `${label.toLowerCase()}s`;
  const emptyLabel = allLabel ?? `All ${searchLabel}`;

  useEffect(() => {
    if (!open) return;
    function closeOutside(event: Event) {
      if (event.target instanceof Node && !container.current?.contains(event.target)) {
        setOpen(false);
        setSearch("");
      }
    }
    // WebKit can focus the page between pointerdown on an option and its
    // click. An outside pointer press is independent of that focus change.
    document.addEventListener("pointerdown", closeOutside, true);
    return () => document.removeEventListener("pointerdown", closeOutside, true);
  }, [open]);
  function choose(key: string) {
    onChange(key); setOpen(false); setSearch(""); trigger.current?.focus({preventScroll:true});
  }

  return <div className="field filter-picker" ref={container} onKeyDown={event => {
    if (!open) return;
    if (event.key === "Tab") {
      requestAnimationFrame(()=>{
        if (!container.current?.contains(document.activeElement)) {
          setOpen(false); setSearch("");
        }
      });
    }
    if (event.key === "Escape") {
      event.preventDefault(); setOpen(false); setSearch(""); trigger.current?.focus({preventScroll:true});
    }
    if ((event.key==="ArrowUp"||event.key==="ArrowDown") && event.target instanceof HTMLButtonElement) {
      const buttons=Array.from(container.current?.querySelectorAll<HTMLButtonElement>(".filter-picker-results button")??[]);
      const index=buttons.indexOf(event.target);
      if(index!==-1) {
        event.preventDefault();
        buttons[index+(event.key==="ArrowUp"?-1:1)]?.focus();
      }
    }
  }}>
    <span id={id+"-label"}>{label}</span>
    <input type="hidden" name={name} value={value}/>
    <button type="button" ref={trigger} className="filter-picker-trigger"
      aria-labelledby={id+"-label "+id+"-value"} aria-expanded={open} aria-controls={open ? id : undefined}
      disabled={disabled} onClick={()=>{setOpen(!open);setSearch("");}}>
      <span id={id+"-value"} title={selected?.name}>{selected?.name ?? (disabled ? disabledLabel : emptyLabel)}</span>
      <ChevronDown size={14} aria-hidden="true"/>
    </button>
    {open && <div className="filter-picker-panel" id={id}>
      <input type="search" aria-label={`Search ${searchLabel}`} placeholder={`Search ${searchLabel}`}
        value={search} onChange={event=>setSearch(event.target.value)} autoFocus
        onKeyDown={event=>{if(event.key==="Enter"){event.preventDefault();if(visible.length===1)choose(visible[0].key);}
          if(event.key==="ArrowDown"){event.preventDefault();container.current?.querySelector<HTMLButtonElement>(".filter-picker-results [role=group] button")?.focus();}}}/>
      <div className="filter-picker-results">
        {allowClear&&<button type="button" aria-pressed={!selected} onClick={()=>choose("")}>{emptyLabel}</button>}
        {groups.map(group=>{
          const entries = visible.filter(option=>option.group===group);
          return entries.length>0 && <div key={group} role="group" aria-label={group}>
            {group && <p>{group}</p>}
            {entries.map(option=><button type="button" key={option.key} aria-pressed={value===option.key}
              onClick={()=>choose(option.key)}>{option.name}</button>)}
          </div>;
        })}
        {!visible.length && <p>No matching {searchLabel}</p>}
      </div>
    </div>}
  </div>;
}
