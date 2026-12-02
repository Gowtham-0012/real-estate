import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ArrowRight, Bookmark, Building2, MapPin, X } from 'lucide-react';
import L from 'leaflet';

type Sale = {
  id:string; bbl:string|null; state:string; qualification:string; source_url:string; bedrooms:number|null; bathrooms:number|null; address:string; unit:string|null; zip:string|null; neighborhood:string;
  building_class:string|null; sale_date:string; sale_price:number; gross_sqft:number|null;
  land_sqft:number|null; year_built:number|null; latitude:number|null; longitude:number|null;
  assessment_year:number|null; land_assessed:number|null; total_assessed:number|null;
  taxable_assessed:number|null; assessed_improvement_difference:number|null;
  similarity_score?:number; distance_km?:number|null; reason?:string;
};
type Details = {sale:Sale; history:Pick<Sale,'id'|'sale_date'|'sale_price'>[]; source_url:string};
type SalePage = {items:Sale[];next_offset:number|null;status:string;source_url:string|null};
type Request = <T>(path:string, options?:RequestInit)=>Promise<T>;
type State = {state:string; name:string};
type BookmarkItem = {kind:'sale'|'market';item_id:string};
const money = new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:0});
const currency = (value:number|null) => value===null?'Unavailable':money.format(value);
const amount = (value:number|null) => value===null?'Unavailable':value.toLocaleString('en-US');
const address = (sale:Sale) => (sale.address || (sale.bbl ? 'Parcel ' + sale.bbl : 'Recorded property')) + (sale.unit ? ' · ' + sale.unit : '');
const json = (body:unknown):RequestInit => ({method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});

function PropertyMap({sale,candidates}:{sale:Sale;candidates:Sale[]}) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(()=>{
    if (!box.current || sale.latitude===null || sale.longitude===null) return;
    const map=L.map(box.current,{scrollWheelZoom:false}).setView([sale.latitude,sale.longitude],14);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',maxZoom:19}).addTo(map);
    const locations:L.LatLngTuple[]=[];
    for (const record of [sale,...candidates]) {
      if(record.latitude===null||record.longitude===null) continue;
      const label=document.createElement('span');
      label.textContent=address(record);
      const point:L.LatLngTuple=[record.latitude,record.longitude];
      locations.push(point);
      L.circleMarker(point,{radius:record.id===sale.id?9:6,fillOpacity:.85,color:record.id===sale.id?'#174136':'#315f93'}).bindPopup(label).addTo(map);
    }
    if(locations.length>1) map.fitBounds(locations,{padding:[22,22],maxZoom:15});
    return ()=>{map.remove();};
  },[sale,candidates]);
  return sale.latitude===null||sale.longitude===null ? <p className="muted">Parcel coordinates are unavailable for this sale.</p> : <div className="map property-map" aria-label="Map of recorded parcel and nearby candidates" ref={box}/>;
}

export function Sales({request,states,onSave,selectedId,onSelected}:{request:Request;states:State[];onSave:(item:BookmarkItem)=>Promise<void>;selectedId:string;onSelected:(id:string)=>void}) {
  const [results,setResults]=useState<SalePage|null>(null);
  const [error,setError]=useState('');
  const [detailError,setDetailError]=useState('');
  const [busy,setBusy]=useState(false);
  const [details,setDetails]=useState<Details|null>(null);
  const [candidates,setCandidates]=useState<Sale[]>([]);
  const [candidateStatus,setCandidateStatus]=useState('');
  const [selected,setSelected]=useState<Sale[]>([]);
  const [comparison,setComparison]=useState<Sale[]>([]);
  const [saveMessage,setSaveMessage]=useState('');
  const [filters,setFilters]=useState(new URLSearchParams({state:'NY'}));
  const pending=useRef<AbortController|null>(null);

  async function search(params:URLSearchParams,offset=0) {
    pending.current?.abort();
    const controller=new AbortController();
    pending.current=controller;
    setError('');
    setBusy(true);
    try {
      const query=new URLSearchParams(params);
      query.set('offset',String(offset));
      const page=await request<SalePage>('/properties/search?'+query,{signal:controller.signal});
      setResults(previous=>offset&&previous?{...page,items:[...previous.items,...page.items]}:page);
    } catch (reason) {if(!controller.signal.aborted) setError((reason as Error).message);}
    finally {if(!controller.signal.aborted) setBusy(false);}
  }
  useEffect(()=>{void search(new URLSearchParams({state:'NY'}));return ()=>pending.current?.abort();},[]);
  useEffect(()=>{
    const controller=new AbortController();
    setDetails(null);setCandidates([]);setDetailError('');setCandidateStatus('');setSaveMessage('');
    if (!selectedId) return;
    request<Details>('/properties/'+selectedId,{signal:controller.signal})
      .then(setDetails).catch(reason=>{if(!controller.signal.aborted)setDetailError(reason.message);});
    request<{items:Sale[]}>('/comparables/'+selectedId,{signal:controller.signal})
      .then(data=>{setCandidates(data.items);setCandidateStatus(data.items.length?'':'No similar recorded sales with enough comparable features.');})
      .catch(()=>{if(!controller.signal.aborted)setCandidateStatus('Similar sales could not be loaded.');});
    return ()=>controller.abort();
  },[selectedId]);

  function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const params=new URLSearchParams();
    for(const [key,value] of new FormData(event.currentTarget)) if(String(value).trim()) params.set(key,String(value));
    setFilters(params);setResults(null);void search(params);
  }
  function toggle(sale:Sale) {
    setComparison([]);
    setSelected(previous=>previous.some(record=>record.id===sale.id)?previous.filter(record=>record.id!==sale.id):previous.length<4?[...previous,sale]:previous);
  }
  async function compare() {
    try {setError('');setComparison((await request<{items:Sale[]}>('/properties/compare',json({ids:selected.map(item=>item.id)}))).items);}
    catch(reason){setError((reason as Error).message);}
  }
  function view(id:string) {
    onSelected(id);
    document.getElementById('sale-detail')?.scrollIntoView({behavior:'smooth'});
  }
  async function save(sale:Sale) {
    try {await onSave({kind:'sale',item_id:sale.id});setSaveMessage('Sale saved.');}
    catch(reason){setSaveMessage((reason as Error).message);}
  }
  const totals: [string,(sale:Sale)=>string][]=[
    ['Recorded sale price',sale=>currency(sale.sale_price)],['Sale date',sale=>sale.sale_date],
    ['Gross building area (sq ft)',sale=>amount(sale.gross_sqft)],['Lot area (sq ft)',sale=>amount(sale.land_sqft)],
    ['Year built',sale=>sale.year_built?String(sale.year_built):'Unavailable'],
    ['Bedrooms',sale=>amount(sale.bedrooms)],['Bathrooms',sale=>amount(sale.bathrooms)],
    ['Building class',sale=>sale.building_class??'Unavailable'],['Total assessed value',sale=>currency(sale.total_assessed)],
  ];
  return <section className="wrap section" id="sales">
    <p className="eyebrow">PROPERTY RECORDS</p><h2>Explore historical sales</h2>
    <p className="body-copy">Browse public transaction records from New York City, Connecticut, and Cook County, Illinois. Search by address, neighborhood, ZIP code, or parcel where available.</p>
    <form className="panel sale-filters" onSubmit={submit}>
      <label>State<select name="state" defaultValue="NY">{states.length?states.map(state=><option key={state.state} value={state.state}>{state.name}</option>):<option value="NY">New York</option>}</select></label>
      <label>Address, neighborhood or parcel<input name="q" maxLength={100} placeholder="Search recorded sales"/></label>
      <label>ZIP code<input name="zip_code" inputMode="numeric" pattern="[0-9]{5}" maxLength={5}/></label>
      <label>Minimum sale price<input name="min_price" type="number" min="1"/></label>
      <label>Maximum sale price<input name="max_price" type="number" min="1"/></label>
      <label>Building type<select name="single_family"><option value="false">All classes</option><option value="true">One-family classes</option></select></label>
      <label>Minimum bedrooms<input name="min_bedrooms" type="number" min="0" max="30" /></label>
      <label>Minimum bathrooms<input name="min_bathrooms" type="number" min="0" max="30" step="0.5" /></label>
      <button className="button" disabled={busy}>Search sales <ArrowRight size={16}/></button>
    </form>
    {busy&&<p role="status" className="notice">Loading historical sales…</p>}
    {error&&<p role="alert" className="notice">{error}</p>}
    {results?.status==='no_property_source'&&<p className="notice">Historical property records are unavailable for this state. <a href="#markets" className="source">Open the market explorer</a></p>}
    {results?.status==='source_reported_sales'&&results.items.length===0&&<p className="notice">No recorded sales match these filters.</p>}
    <div className="sale-cards">{results?.items.map(sale=><article className="panel sale-card" key={sale.id}>
      <div className="sale-label"><Building2 size={16}/> Recorded sale</div>
      <h3>{currency(sale.sale_price)}</h3><button className="address" onClick={()=>view(sale.id)}>{address(sale)}</button>
      <p className="muted">{sale.neighborhood} · {sale.state}{sale.zip?' · '+sale.zip:''}</p><p className="muted">{sale.sale_date}</p>
      <div className="sale-actions"><button className="secondary" onClick={()=>view(sale.id)}>View details</button><button className="secondary" aria-pressed={selected.some(item=>item.id===sale.id)} disabled={selected.length>=4&&!selected.some(item=>item.id===sale.id)} onClick={()=>toggle(sale)}>{selected.some(item=>item.id===sale.id)?'Selected':'Compare'}</button></div>
    </article>)}</div>
    {results?.next_offset!=null&&<button className="secondary" disabled={busy} onClick={()=>void search(filters,results.next_offset!)}>More sales</button>}
    {selected.length>0&&<div className="panel compare"><h3>Compare sales</h3><div className="selected-sales">{selected.map(item=><button key={item.id} className="secondary" onClick={()=>toggle(item)}>{address(item)} <X size={14}/></button>)}</div><button className="button" disabled={selected.length<2} onClick={()=>void compare()}>Compare {selected.length} selected</button>
    {comparison.length>0&&<div className="table-scroll"><table><thead><tr><th>Property fact</th>{comparison.map(item=><th key={item.id}>{address(item)}</th>)}</tr></thead><tbody>{totals.map(([label,render])=><tr key={label}><th>{label}</th>{comparison.map(item=><td key={item.id}>{render(item)}</td>)}</tr>)}</tbody></table></div>}</div>}
    <div id="sale-detail" className="sale-detail">
      {detailError&&<p role="alert" className="notice">{detailError}</p>}
      {selectedId&&!detailError&&!details&&<p role="status" className="notice">Loading sale details…</p>}
      {details&&<div className="panel"><div className="sale-label"><MapPin size={16}/> {details.sale.state === 'NY' ? 'NYC' : details.sale.state} property record</div><h3>{address(details.sale)}</h3><p className="muted">{details.sale.bbl && <>Parcel {details.sale.bbl} &middot; </>}{details.sale.neighborhood}</p>
        <dl className="facts">{totals.map(([label,render])=><div key={label}><dt>{label}</dt><dd>{render(details.sale)}</dd></div>)}</dl>
        <p className="muted">{details.sale.qualification === 'assessor_qualified' ? "The Cook County Assessor published this as an arm's-length sale." : details.sale.qualification === 'nonuse_code_present' ? 'Connecticut reports a non-usable sale code for this transaction.' : "This sale is source-reported. Arm's-length status is unverified."}</p>
        {details.sale.assessment_year!==null&&<p className="notice">Assessment roll {details.sale.assessment_year} · Land {currency(details.sale.land_assessed)} · Improvement difference {currency(details.sale.assessed_improvement_difference)} · Taxable assessed value {currency(details.sale.taxable_assessed)}</p>}
        <div className="sale-actions"><button className="secondary" onClick={()=>void save(details.sale)}><Bookmark size={15}/> Save sale</button><button className="secondary" onClick={()=>window.print()}>Print sale record</button></div>
        {saveMessage&&<p className="notice" role="status">{saveMessage}</p>}
        <PropertyMap sale={details.sale} candidates={candidates}/>
        <h3>Recorded transaction history</h3><ul>{details.history.map(item=><li key={item.id}>{item.sale_date} · {currency(item.sale_price)}</li>)}</ul>
        <h3>Similar historical sales</h3><p className="muted">Candidates use the same ZIP and building class, similar reported gross area, and an earlier sale date. Sale qualification and price adjustments are pending.</p>
        {candidateStatus&&<p className="notice">{candidateStatus}</p>}
        <div className="sale-cards">{candidates.map(item=><button className="panel sale-card candidate" key={item.id} onClick={()=>view(item.id)}><strong>{address(item)}</strong><span>{currency(item.sale_price)} · {item.sale_date}</span><small>{Math.round((item.similarity_score??0)*100)}% feature similarity{item.distance_km!=null?' · '+item.distance_km+' km':''}</small></button>)}</div>
        <a className="source" href={details.source_url}>{details.sale.state==='NY'?'NYC Department of Finance':details.sale.state==='IL'?'Cook County Assessor':'Connecticut Office of Policy and Management'} <ArrowRight size={14}/></a>
      </div>}
    </div>
  </section>;
}

type User = {email:string;role:string};
type Admin = {accounts:number;markets:number;source_reported_sales:number;model_status:string};
export function Account({request,loadMarket,openSale,revision}:{request:Request;loadMarket:(id:string)=>void;openSale:(id:string)=>void;revision:number}) {
  const [user,setUser]=useState<User|null>(null);
  const [saved,setSaved]=useState<BookmarkItem[]>([]);
  const [register,setRegister]=useState(false);
  const [message,setMessage]=useState('');
  const [admin,setAdmin]=useState<Admin|null>(null);
  useEffect(()=>{request<User>('/auth/me').then(setUser).catch(()=>{});},[]);
  useEffect(()=>{if(user) request<{items:BookmarkItem[]}>('/saved-properties').then(data=>setSaved(data.items)).catch(reason=>setMessage(reason.message));},[user,revision]);
  async function signIn(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();setMessage('');
    const values=Object.fromEntries(new FormData(event.currentTarget));
    try {setUser(await request<User>(register?'/auth/register':'/auth/login',json(values)));}
    catch(reason){setMessage((reason as Error).message);}
  }
  async function signOut() {
    try {await request('/auth/logout',{method:'POST'});setUser(null);setSaved([]);setAdmin(null);setMessage('Signed out.');}
    catch(reason){setMessage((reason as Error).message);}
  }
  async function remove(item:BookmarkItem) {
    try {await request('/saved-properties/'+item.kind+'/'+encodeURIComponent(item.item_id),{method:'DELETE'});setSaved(previous=>previous.filter(value=>value.kind!==item.kind||value.item_id!==item.item_id));}
    catch(reason){setMessage((reason as Error).message);}
  }
  async function openAdmin() {
    try {setAdmin(await request<Admin>('/admin/status'));}
    catch(reason){setMessage((reason as Error).message);}
  }
  return <><section className="wrap section" id="account"><h2>{user?'Saved markets and sales':'Your EstateIQ account'}</h2>
    {user?<div className="panel account-panel"><div className="account-row"><p>Signed in as <strong>{user.email}</strong></p><button className="secondary" onClick={()=>void signOut()}>Sign out</button></div>
      {saved.length===0&&<p className="muted">Use Save market or Save sale to bookmark a record.</p>}
      {saved.map(item=><div className="account-row" key={item.kind+item.item_id}><button className="source" onClick={()=>item.kind==='market'?loadMarket(item.item_id):openSale(item.item_id)}>Open saved {item.kind} · {item.item_id.slice(0,20)}</button><button className="secondary" onClick={()=>void remove(item)}>Remove</button></div>)}
      {user.role==='admin'&&<a href="#admin" className="source">Open administration</a>}
    </div>:<form className="panel account-panel" onSubmit={signIn}><div className="filters"><label>Email<input name="email" type="email" autoComplete="email" required maxLength={254}/></label><label>Password<input name="password" type="password" autoComplete={register?'new-password':'current-password'} required minLength={12} maxLength={128}/></label></div><div className="sale-actions"><button className="button">{register?'Create account':'Sign in'}</button><button className="secondary" type="button" onClick={()=>{setRegister(!register);setMessage('');}}>{register?'Use existing account':'Register'}</button></div></form>}
    {message&&<p className="notice" role="status">{message}</p>}
  </section>{user?.role==='admin'&&<section className="admin-section" id="admin"><div className="wrap section"><p className="eyebrow">ESTATEIQ OPERATIONS</p><h2>Administration</h2><div className="panel"><button className="secondary" onClick={()=>void openAdmin()}>Load system status</button>{admin&&<dl className="facts"><div><dt>Accounts</dt><dd>{admin.accounts}</dd></div><div><dt>State and DC markets</dt><dd>{admin.markets}</dd></div><div><dt>Historical records</dt><dd>{admin.source_reported_sales.toLocaleString()}</dd></div><div><dt>Valuation model</dt><dd>{admin.model_status}</dd></div></dl>}</div></div></section>}</>;
}


