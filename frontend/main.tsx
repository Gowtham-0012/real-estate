import { useEffect, useRef, useState, type FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import { ArrowDownRight, ArrowRight, ArrowUpRight, Building2, ChartNoAxesCombined, House, MapPin, Search, ShieldCheck } from 'lucide-react';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import L from 'leaflet';
import type { GeoJsonObject } from 'geojson';
import 'leaflet/dist/leaflet.css';
import './style.css';
import { Account, Sales } from './Sales';
import { Valuation } from './Valuation';

type StateMarket = {state: string; name: string; status: string; region_id: string; typical_home_value: number | null};
type Region = {region_id: string; name: string; level: string; state: string; county_name: string | null; city: string | null};
type Observation = {month: string; typical_home_value: number};
type Trend = {region: Region; history: Observation[]; latest: Observation | null; year_change_pct: number | null; month_change_pct: number | null; source_url: string};
type RegionPage = {items: Region[]; next_offset: number | null};
const money = new Intl.NumberFormat('en-US', {style:'currency',currency:'USD',maximumFractionDigits:0});
const formatMonth = (value:string) => new Date(value + 'T12:00:00Z').toLocaleDateString('en-US',{month:'long',year:'numeric',timeZone:'UTC'});
const levels = [['county','County'],['city','City'],['zip','ZIP code'],['neighborhood','Neighborhood'],['msa','Metro area']];

async function request<T>(path:string, options?:RequestInit):Promise<T> {
  const response = await fetch('/api/v1' + path, options);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'EstateIQ could not load this request. Check that the backend is running.');
  }
  return response.status === 204 ? undefined as T : response.json();
}

function MarketMap({onState,cookSelected}:{onState:(code:string)=>void;cookSelected:boolean}) {
  const container = useRef<HTMLDivElement>(null);
  const onSelect = useRef(onState);
  const mapRef = useRef<L.Map|null>(null);
  const [boundaryError,setBoundaryError] = useState(false);
  onSelect.current = onState;
  useEffect(() => {
    if (!container.current) return;
    const map = L.map(container.current,{scrollWheelZoom:false}).setView([39,-98],3);
    mapRef.current = map;
    const cancel = new AbortController();
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
      attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      maxZoom:18,
    }).addTo(map);
    fetch('/states.geojson',{signal:cancel.signal})
      .then(response => { if (!response.ok) throw new Error(); return response.json() as Promise<GeoJsonObject>; })
      .then(data => L.geoJSON(data,{
        style: {color:'#173f34',weight:1.2,fillColor:'#248369',fillOpacity:.22},
        onEachFeature(feature,layer) {
          const postal = feature.properties?.state;
          const name = feature.properties?.name;
          if (!postal || !name) return;
          const label = document.createElement('span');
          label.textContent = name;
          layer.bindTooltip(label);
          layer.on('click',() => onSelect.current(postal));
        },
      }).addTo(map))
      .catch(() => { if(!cancel.signal.aborted) setBoundaryError(true); });
    return () => {cancel.abort(); map.remove(); mapRef.current=null;};
  },[]);
  useEffect(()=>{
    if(!cookSelected||!mapRef.current) return;
    const map=mapRef.current;
    const cancel=new AbortController();
    let boundary:L.GeoJSON|null=null;
    fetch('/cook-county.geojson',{signal:cancel.signal})
      .then(response=>{if(!response.ok) throw new Error();return response.json() as Promise<GeoJsonObject>;})
      .then(data=>{
        boundary=L.geoJSON(data,{style:{weight:2.5,color:'#245f90',fillOpacity:.35}}).bindTooltip('Cook County').addTo(map);
        map.fitBounds(boundary.getBounds(),{padding:[15,15],maxZoom:10});
      }).catch(()=>{});
    return ()=>{cancel.abort();boundary?.remove();};
  },[cookSelected]);
  return <><div ref={container} className="map" aria-label="Interactive map of United States housing markets" />{boundaryError && <p className="muted">State boundaries could not load. Select a state from the form.</p>}</>;
}

function App() {
  const [selectedSale,setSelectedSale] = useState('');
  const [savedRevision,setSavedRevision] = useState(0);
  const [saveStatus,setSaveStatus] = useState('');
  const [states,setStates] = useState<StateMarket[]>([]);
  const [state,setState] = useState('');
  const [level,setLevel] = useState('');
  const [filter,setFilter] = useState('');
  const [search,setSearch] = useState('');
  const [found,setFound] = useState<RegionPage | null>(null);
  const [options,setOptions] = useState<Region[]>([]);
  const [trend,setTrend] = useState<Trend | null>(null);
  const [initialError,setInitialError] = useState('');
  const [marketError,setMarketError] = useState('');
  const [searchError,setSearchError] = useState('');
  const [loading,setLoading] = useState(false);
  const [finding,setFinding] = useState(false);
  const [historyRange,setHistoryRange] = useState('5');
  const currentTrend = useRef<AbortController|null>(null);
  const currentSearch = useRef<AbortController|null>(null);
  const selectedState = states.find(item => item.state === state);

  useEffect(() => {
    request<StateMarket[]>('/states').then(setStates).catch(error=>setInitialError(error.message));
    loadTrend(null);
    return () => {currentTrend.current?.abort();currentSearch.current?.abort();};
  },[]);

  useEffect(() => {
    setOptions([]);
    if (!state || !level) return;
    const controller = new AbortController();
    const params = new URLSearchParams({state,level,limit:'100',q:filter});
    request<RegionPage>('/regions?' + params,{signal:controller.signal})
      .then(page=>setOptions(page.items))
      .catch(error=>{if(!controller.signal.aborted) setMarketError(error.message);});
    return () => controller.abort();
  },[state,level,filter]);

  async function loadTrend(id:string|null) {
    currentTrend.current?.abort();
    const controller = new AbortController();
    currentTrend.current = controller;
    setLoading(true);
    setMarketError('');
    try {
      setTrend(await request<Trend>('/market-trends' + (id ? '/' + encodeURIComponent(id) : ''),{signal:controller.signal}));
    } catch (error) {
      if(!controller.signal.aborted) {setTrend(null);setMarketError((error as Error).message);}
    } finally {if(!controller.signal.aborted) setLoading(false);}
  }

  function pickState(code:string) {
    setState(code);
    setLevel('');
    setFilter('');
    setMarketError('');
    void loadTrend(code || null);
  }

  async function findMarkets(event?:FormEvent, offset=0) {
    event?.preventDefault();
    if (!search.trim()) return;
    currentSearch.current?.abort();
    const controller = new AbortController();
    currentSearch.current = controller;
    setSearchError('');
    setFinding(true);
    if (!offset) setFound(null);
    const params = new URLSearchParams({q:search.trim(),limit:'8',offset:String(offset)});
    try {
      const result = await request<RegionPage>('/regions?' + params,{signal:controller.signal});
      setFound(previous => offset && previous ? {...result,items:[...previous.items,...result.items]} : result);
    } catch(error) {
      if(!controller.signal.aborted) setSearchError((error as Error).message);
    } finally {if(!controller.signal.aborted) setFinding(false);}
  }

  function chooseRegion(region:Region) {
    setState(region.state || '');
    setLevel('');
    setFilter('');
    void loadTrend(region.region_id);
    document.getElementById('markets')?.scrollIntoView({behavior:'smooth'});
  }

  async function saveItem(item:{kind:'market'|'sale';item_id:string}) {
    await request('/saved-properties',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(item)});
    setSavedRevision(value=>value+1);
  }
  function openSale(id:string) {
    setSelectedSale(id);
    window.location.hash='sale-detail';
  }
  function openMarket(id:string) {
    setLevel('');
    setFilter('');
    setState(states.find(item=>item.region_id===id)?.state??'');
    void loadTrend(id);
    window.location.hash='markets';
  }
  const history = trend?.history ?? [];
  const cutoff = trend?.latest?.month ? Number(trend.latest.month.slice(0,4))-Number(historyRange) : 0;
  const chart = historyRange === 'all' ? history : history.filter(item=>Number(item.month.slice(0,4))>=cutoff);
  const popular = ['CA','TX','NY','FL'].flatMap(code=>states.filter(item=>item.state===code));

  return <>
    <header className="header"><div className="wrap header-inner">
      <a className="logo" href="#" aria-label="EstateIQ home"><span><House size={21}/></span>Estate<span className="iq">IQ</span></a>
      <nav aria-label="Main navigation"><a href="#markets">Explore markets</a><a href="#sales">Sold properties</a><a href="#account">My account</a></nav>
      <details className="mobile-nav"><summary>Menu</summary><nav aria-label="Mobile navigation"><a href="#markets">Explore markets</a><a href="#sales">Sold properties</a><a href="#account">My account</a></nav></details>
      <a className="button header-cta" href="#estimate">Estimate a home <ArrowUpRight size={16}/></a>
    </div></header>
    <main className="min-h-screen antialiased">
      <section className="hero"><div className="wrap hero-inner">
        <p className="eyebrow"><MapPin size={15}/> US REAL ESTATE INTELLIGENCE</p>
        <h1>Find your market.<br/><em>Know its value.</em></h1>
        <p className="hero-copy">Follow home values across the country and see what the data says about the places you care about.</p>
        <form className="search" onSubmit={event=>void findMarkets(event)}>
          <Search size={20} aria-hidden="true"/>
          <input aria-label="Search a state, city, county, ZIP code or neighborhood" placeholder="State, city, ZIP code or neighborhood" value={search} onChange={event=>{currentSearch.current?.abort();setFinding(false);setSearch(event.target.value);setFound(null);setSearchError('');}} required maxLength={100}/>
          <button className="button" disabled={finding}>{finding?'Searching…':'Search markets'} <ArrowRight size={17}/></button>
        </form>
        <div className="hero-pills"><span>Popular markets</span>{popular.map(item=><button key={item.state} onClick={()=>{pickState(item.state);location.hash='markets';}}>{item.name}<ArrowUpRight size={12}/></button>)}</div>
        {searchError && <p role="alert" className="hero-error">{searchError}</p>}
      </div></section>
      {found && <section className="wrap search-results"><h2>Market search results</h2>
        {found.items.length === 0 && <p>No market matches this search.</p>}
        <div className="results">{found.items.map(region=><button key={region.region_id} onClick={()=>chooseRegion(region)}><MapPin size={17}/><span><strong>{region.name}</strong><small>{region.level} {region.state ? '· '+region.state : ''}</small></span><ArrowUpRight size={15}/></button>)}</div>
        {found.next_offset !== null && <button className="secondary" disabled={finding} onClick={()=>void findMarkets(undefined,found.next_offset!)}>More markets</button>}
      </section>}
      <section className="band"><div className="wrap band-inner"><span><Building2 size={19}/> All 50 states and DC</span><span><ChartNoAxesCombined size={19}/> Monthly housing trends</span><span><ShieldCheck size={19}/> Zillow Research data</span></div></section>
      <section className="wrap section" id="markets">
        <p className="eyebrow">MARKET EXPLORER</p>
        <h2>Explore US housing markets</h2>
        <p className="body-copy">Track typical home values across states, counties, cities, ZIP codes and neighborhoods.</p>
        {initialError && <p className="notice" role="alert">{initialError}</p>}
        <div className="layout"><div className="panel trend">
          <div className="filters">
            <label>State<select aria-label="State" value={state} onChange={event=>pickState(event.target.value)}><option value="">United States</option>{states.map(item=><option key={item.state} value={item.state}>{item.name}</option>)}</select></label>
            <label>Local geography<select aria-label="Local geography" disabled={!state} value={level} onChange={event=>{setLevel(event.target.value);setFilter('');void loadTrend(state);}}><option value="">State overview</option>{levels.map(([value,name])=><option key={value} value={value}>{name}</option>)}</select></label>
            {level && <label>Filter by name or ZIP<input value={filter} onChange={event=>setFilter(event.target.value)} maxLength={100} placeholder="Filter market choices"/></label>}
            {level && <label>Market<select aria-label="Market" value={trend?.region.level===level?trend.region.region_id:''} onChange={event=>void loadTrend(event.target.value||state)}><option value="">Select a market</option>{options.map(region=><option key={region.region_id} value={region.region_id}>{region.name}{region.county_name && region.level!=='county'?' · '+region.county_name:''}</option>)}</select></label>}
          </div>
          {marketError && <p className="notice" role="alert">{marketError}</p>}
          {loading && <p role="status" className="skeleton">Loading market history…</p>}
          {!loading && trend && <>
            <div className="chart-head tabular-nums"><div><p className="muted">{trend.region.name} · Typical home value</p><strong>{trend.latest ? money.format(trend.latest.typical_home_value) : 'Unavailable'}</strong></div>
            {trend.year_change_pct!==null&&<span className={'change '+(trend.year_change_pct<0?'negative':'')}>{trend.year_change_pct<0?<ArrowDownRight size={15}/>:<ArrowUpRight size={15}/>} {trend.year_change_pct.toFixed(1)}% year over year</span>}</div>
            <div className="chart-controls"><span>{trend.latest ? formatMonth(trend.latest.month) : ''}{trend.month_change_pct!==null?' · '+trend.month_change_pct.toFixed(1)+'% month over month':''}</span><select aria-label="Chart date range" value={historyRange} onChange={event=>setHistoryRange(event.target.value)}><option value="5">Last 5 years</option><option value="10">Last 10 years</option><option value="all">All history</option></select></div>
            {chart.length>0&&<div className="chart" aria-label="Historical monthly typical home values"><ResponsiveContainer width="100%" height="100%"><AreaChart data={chart} margin={{top:8,right:8,bottom:3,left:3}}><CartesianGrid vertical={false} stroke="#e8eee8"/><XAxis dataKey="month" tickFormatter={value=>String(value).slice(0,4)} minTickGap={30} tickLine={false}/><YAxis tickFormatter={value=>'$'+Math.round(Number(value)/1000)+'k'} width={58} tickLine={false} domain={['auto','auto']}/><Tooltip formatter={value=>[money.format(Number(value)),'Typical home value']} labelFormatter={value=>formatMonth(String(value))}/><Area type="linear" dataKey="typical_home_value" stroke="#14664e" strokeWidth={2} fill="#d2e8de" isAnimationActive={false}/></AreaChart></ResponsiveContainer></div>}
                        <div className="sale-actions"><a className="source" href={trend.source_url}>Zillow Research Home Value Index <ArrowUpRight size={13}/></a>
            <button className="secondary" onClick={()=>{setSaveStatus('');void saveItem({kind:'market',item_id:trend.region.region_id}).then(()=>setSaveStatus('Market saved.')).catch(reason=>setSaveStatus(reason.message));}}>Save market</button></div>
            {saveStatus&&<p className="notice" role="status">{saveStatus}</p>}
          </>}
        </div><aside className="panel map-panel"><div className="map-heading"><MapPin size={19}/><h3>Browse by state</h3></div><MarketMap onState={pickState} cookSelected={trend?.region.region_id==='county:139'}/><p className="muted">{selectedState ? selectedState.name+' · '+selectedState.status : 'Select a state boundary to view its housing trends.'}</p></aside></div>
      </section>
      <Sales request={request} states={states} onSave={saveItem} selectedId={selectedSale} onSelected={setSelectedSale}/>
      <Valuation key={trend?.region.region_id} market={loading?null:trend?.region??null} request={request}/>
      <Account request={request} loadMarket={openMarket} openSale={openSale} revision={savedRevision}/>
      <section className="wrap section methodology" id="methodology"><p className="eyebrow">METHODOLOGY</p><h2>What the numbers measure</h2><p className="body-copy">Market trends use the Zillow Home Value Index, a monthly measure of typical home value. Property-specific estimates require qualified closed sales and a validated model for the selected market.</p><a className="source" href="https://www.zillow.com/research/data/">Explore the source data <ArrowUpRight size={14}/></a></section>
    </main>
    <footer><div className="wrap footer-inner"><a className="logo" href="#"><span><House size={20}/></span>Estate<span className="iq">IQ</span></a><span>US real estate market research</span></div></footer>
  </>;
}

createRoot(document.getElementById('root')!).render(<App/>);


