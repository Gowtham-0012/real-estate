import {useEffect,useState,type FormEvent} from 'react';
import {ArrowRight} from 'lucide-react';

type Market = {region_id:string;name:string;level:string;state:string};
type Comparable = {parcel_id:string;sale_date:string;sale_price:number;distance_km:number;building_sqft:number;similarity_score:number};
type Availability = {deployed_models:string[];evaluation?:{time_splits:{test:{first:string;last:string}}}};
type Result = {status:'experimental';estimated_value:number;lower:number;upper:number;price_per_sqft:number;
   region:Market;valuation_date:string;data_through:string;method:string;observed_coverage:number;
   message:string;interval_note:string;regional_typical_home_value:{typical_home_value:number}} |
  {status:'indicative';indicative_value:number;region:Market;valuation_date:string;data_through:string;
   method:string;evidence_quality:string;message:string;location_note:string|null;source_url:string} |
  {status:'insufficient_data';message:string;regional_typical_home_value:{typical_home_value:number;month:string}|null;region:Market} |
  {status:'estimated';estimated_value:number;lower:number;upper:number;valuation_date:string;price_per_sqft:number;
   observed_coverage:number;model_version:string;factors:{factor:string;difference_usd:number}[];explanation:string;breakdown_status:string;comparable_sales:Comparable[];comparable_method:string};
type Request = <T>(path:string, options?:RequestInit)=>Promise<T>;
const money = new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:0});
const formatMonth = (value:string)=>new Date(value+'T12:00:00Z').toLocaleDateString('en-US',{month:'long',year:'numeric',timeZone:'UTC'});

export function Valuation({market,request}:{market:Market|null;request:Request}) {
  const [result,setResult]=useState<Result|null>(null);
  const [payload,setPayload]=useState<RequestInit|null>(null);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const [dates,setDates]=useState<{first:string;last:string}|null>(null);
  const [mode,setMode]=useState<'experimental'|'current'|'historical'>('experimental');
  const historical=mode==='historical';
  const experimental=mode==='experimental';
  const supportedMarket=market && ['state','county','city','zip'].includes(market.level);
  const cook=market?.level==='county' && market.state==='IL' && market.name==='Cook County';
  useEffect(()=>{
    if(!cook) return;
    const controller=new AbortController();
    request<Availability>('/model-metrics',{signal:controller.signal})
      .then(data=>{if(data.deployed_models.length&&data.evaluation) setDates(data.evaluation.time_splits.test);})
      .catch(()=>{});
    return ()=>controller.abort();
  },[cook]);
  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if(!market) return;
    const form=new FormData(event.currentTarget);
    const number=(field:string)=>form.get(field) ? Number(form.get(field)) : null;
    const body={
      region_id:market.region_id,mode,
      zip_code:form.get('zip_code')||null,property_type:form.get('property_type'),living_area:number('living_area'),
      bedrooms:number('bedrooms'),bathrooms:number('bathrooms'),lot_area:number('lot_area'),
      year_built:number('year_built'),valuation_date:form.get('valuation_date')||null,
      latitude:number('latitude'),longitude:number('longitude'),
    };
    const options={method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)};
    setError('');setResult(null);setBusy(true);
    try {setResult(await request<Result>('/valuations',options));setPayload(options);}
    catch(reason){setError((reason as Error).message);}
    finally{setBusy(false);}
  }
  async function download() {
    if(!payload) return;
    try {
      const response=await fetch('/api/v1/valuations/report',payload);
      if(!response.ok) throw new Error('The valuation report could not be generated.');
      const url=URL.createObjectURL(await response.blob());
      const link=document.createElement('a');
      link.href=url;
      link.download=response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1] ?? 'estateiq-valuation.pdf';
      link.click();
      window.setTimeout(()=>URL.revokeObjectURL(url),1000);
    } catch (reason) {setError((reason as Error).message);}
  }
  return <section className="value-section" id="estimate"><div className="wrap layout">
    <div><p className="eyebrow">HOME VALUATION</p><h2>Check home value</h2><p className="body-copy">Choose a county, city or ZIP in the Market Explorer. You can also choose a state and enter a ZIP below.</p></div>
    <form className="panel estimate" onSubmit={submit}>
      <label>Valuation method<select value={mode} onChange={event=>{setMode(event.target.value as typeof mode);setResult(null);setError('');}} disabled={busy}>
        <option value="experimental">Experimental house price prediction</option>
        <option value="current">Current regional indication</option>
        {cook&&dates&&<option value="historical">Cook County historical estimate</option>}
      </select></label>
      {historical&&dates&&<p className="historic-range">Historical one-family estimates are available from {dates.first} through {dates.last}.</p>}
      <h3>{supportedMarket ? market.name : 'Select a state or local market'}</h3>
      <div className="filters">
        <label>Property type<select name="property_type"><option value="single_family">Single-family home</option><option value="condo">Condo</option><option value="townhouse">Townhouse</option><option value="multifamily">Multifamily</option><option value="land">Land</option></select></label>
        {!historical&&<label>ZIP code, optional<input name="zip_code" type="text" inputMode="numeric" pattern="[0-9]{5}" maxLength={5} placeholder="e.g. 60614"/></label>}
        <label>{historical?"Assessor building area (sq ft)":"Building area (sq ft)"}<input name="living_area" type="number" min="0" max={historical?1000000:50000} required placeholder="e.g. 1,600"/></label>
        <label>Bedrooms<input name="bedrooms" type="number" min="0" max="30" required /></label>
        <label>Bathrooms<input name="bathrooms" type="number" min="0" max="30" step="0.5" required /></label>
        <label>Lot area (sq ft){!experimental&&', optional'}<input name="lot_area" type="number" min="1" max="1000000000" required={experimental}/></label>
        <label>Year built{!experimental&&', optional'}<input name="year_built" type="number" min="1600" max={new Date().getFullYear()} required={experimental}/></label>
        {historical&&<><label>Historical valuation date<input name="valuation_date" type="date" min={dates?.first} max={dates?.last}/></label><label>Parcel latitude<input name="latitude" type="number" step="any" min="-90" max="90"/></label><label>Parcel longitude<input name="longitude" type="number" step="any" min="-180" max="180"/></label></>}
      </div>
      <button className="button" disabled={!supportedMarket||busy}>{busy?'Checking…':'Check valuation'} <ArrowRight size={16}/></button>
      {error&&<p className="notice" role="alert">{error}</p>}
      {result?.status==='insufficient_data'&&<div className="notice" role="status"><strong>{result.region.name}</strong><p>{result.message}</p>{result.regional_typical_home_value&&<p>Regional typical home value in {formatMonth(result.regional_typical_home_value.month)} <strong>{money.format(result.regional_typical_home_value.typical_home_value)}</strong></p>}</div>}
      {result?.status==='experimental'&&<div className="notice" role="status">
        <h3>Experimental estimated price {money.format(result.estimated_value)}</h3>
        <p>{result.region.name} ? {result.valuation_date} ? {money.format(result.price_per_sqft)} per sq ft</p>
        <p>{result.method} ? Market data through {formatMonth(result.data_through)}</p>
        <p>Regional typical home value {money.format(result.regional_typical_home_value.typical_home_value)}</p>
        <p>Exploratory range {money.format(result.lower)} to {money.format(result.upper)}. Historical holdout coverage {(result.observed_coverage*100).toFixed(1)}%.</p>
        <p>{result.interval_note}</p>
        <p>{result.message}</p>
        <button className="secondary" type="button" onClick={()=>void download()}>Download PDF</button>
      </div>}
      {result?.status==='indicative'&&<div className="notice" role="status">
        <h3>Regional price indication {money.format(result.indicative_value)}</h3>
        <p>{result.region.name} &middot; Requested date {result.valuation_date} &middot; Data through {formatMonth(result.data_through)}</p>
        <p>{result.method} &middot; {result.evidence_quality}</p>
        <p>{result.message}</p>
        {result.location_note&&<p>{result.location_note}</p>}
        <a className="source" href={result.source_url}>Zillow Research</a>
        <button className="secondary" type="button" onClick={()=>void download()}>Download PDF</button>
      </div>}
      {result?.status==='estimated'&&<div className="notice" role="status"><h3>Historical estimated value {money.format(result.estimated_value)}</h3>
        <p>{result.valuation_date} · {money.format(result.lower)} to {money.format(result.upper)} · {money.format(result.price_per_sqft)} per sq ft</p>
        <p>{(result.observed_coverage*100).toFixed(1)}% held-out interval coverage · {result.model_version}</p>
        <h4>What influenced this result</h4><p>{result.explanation}</p>
        <ul>{result.factors.map(item=><li key={item.factor}>{item.factor} · {money.format(item.difference_usd)}</li>)}</ul>
        <h4>Comparable historical sales</h4><p>{result.comparable_method}</p>
        <div className="sale-cards">{result.comparable_sales.map(sale=><article className="panel sale-card" key={sale.parcel_id}>
          <div className="sale-label">Parcel {sale.parcel_id}</div><h3>{money.format(sale.sale_price)}</h3>
          <p>{sale.sale_date} · {sale.building_sqft.toLocaleString()} sq ft gross area</p>
          <p>{sale.distance_km} km away · {Math.round(sale.similarity_score*100)}% feature similarity</p>
        </article>)}</div>
        {result.comparable_sales.length===0&&<p>No qualified prior sales met the comparable criteria.</p>}
        <p>{result.breakdown_status}</p><button className="secondary" type="button" onClick={()=>void download()}>Download PDF</button>
      </div>}
    </form>
  </div></section>;
}


