'use client';

import {useEffect, useState} from 'react';
import {api} from '../lib/api';

export type Fence = {
  id: string;
  name: string;
  geometry: GeoJSON.MultiPolygon;
  enabled: boolean;
  dwell_seconds: number;
  alert_on_transition: boolean;
};

type FenceEvent = {
  id: string;
  device_id: string;
  geofence_name: string;
  event_type: 'enter' | 'dwell' | 'exit';
  recorded_at: string;
};

function FenceForm({fence, vertices, onDraw, onSaved}: {
  fence?: Fence;
  vertices: [number, number][];
  onDraw: () => void;
  onSaved: () => void;
}) {
  const [shape, setShape] = useState(fence ? 'keep' : 'draw');
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState('');
  async function save(form: FormData) {
    setSaving(true);
    setFeedback('');
    try {
      const body = {
        name: form.get('name'),
        dwell_seconds: Number(form.get('dwell')),
        alert_on_transition: form.has('transitions'),
      };
      let geometry = {};
      if (shape === 'draw') {
        if (vertices.length < 3) throw new Error('Draw at least three vertices.');
        geometry = {geometry: {type: 'Polygon', coordinates: [[...vertices, vertices[0]]]}};
      } else if (shape === 'circle') {
        geometry = {center: [Number(form.get('longitude')), Number(form.get('latitude'))], radius_m: Number(form.get('radius'))};
      } else if (shape === 'geojson') {
        geometry = {geometry: JSON.parse(String(form.get('geometry')))};
      }
      await api('/geofences' + (fence ? '/' + fence.id : ''), fence ? 'PATCH' : 'POST', {...body, ...geometry});
      setFeedback(fence ? 'Changes saved.' : 'Geofence created.');
      setShape(fence ? 'keep' : 'draw');
      onSaved();
    } catch (error) {
      setFeedback(String(error));
    } finally {
      setSaving(false);
    }
  }

  return <form className="fence-form" onSubmit={event => {
    event.preventDefault();
    void save(new FormData(event.currentTarget));
  }}>
    <h3>{fence ? 'Edit geofence' : 'Create geofence'}</h3>
    <label>Name<input name="name" required maxLength={100} defaultValue={fence?.name}/></label>
    <label>Dwell threshold (seconds)<input name="dwell" type="number" min={1} max={86400} required defaultValue={fence?.dwell_seconds ?? 300}/></label>
    <label>Boundary<select value={shape} onChange={event => setShape(event.target.value)}>
      {fence && <option value="keep">Keep current boundary</option>}
      <option value="draw">Draw polygon on map</option>
      <option value="circle">Circle</option>
      <option value="geojson">Polygon or MultiPolygon GeoJSON</option>
    </select></label>
    {shape === 'draw' && <div className="fence-actions"><button type="button" onClick={onDraw}>Start drawing</button><span>{vertices.length} vertices</span></div>}
    {shape === 'circle' && <div className="fence-coordinates">
      <label>Longitude<input name="longitude" type="number" min={-180} max={180} step="any" required/></label>
      <label>Latitude<input name="latitude" type="number" min={-90} max={90} step="any" required/></label>
      <label>Radius (meters)<input name="radius" type="number" min={10} max={100000} step="any" required/></label>
    </div>}
    {shape === 'geojson' && <label>GeoJSON geometry<textarea name="geometry" rows={5} required defaultValue={fence ? JSON.stringify(fence.geometry) : ''}/></label>}
    <label className="fence-checkbox"><input name="transitions" type="checkbox" defaultChecked={fence?.alert_on_transition}/>Create alerts on entry and exit</label>
    <button className="primary" disabled={saving}>{fence ? 'Save changes' : 'Create geofence'}</button>
    {feedback && <p role="status">{feedback}</p>}
  </form>;
}

export default function GeofenceManager({fences, deviceNames, editable, revision, vertices, onDraw, onLocate, onSaved}: {
  fences: Fence[];
  deviceNames: Map<string, string>;
  editable: boolean;
  revision: number;
  vertices: [number, number][];
  onDraw: () => void;
  onLocate: (fence: Fence) => void;
  onSaved: () => void;
}) {
  const [editing, setEditing] = useState('');
  const [events, setEvents] = useState<FenceEvent[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  useEffect(() => {
    let active = true;
    api<FenceEvent[]>('/geofence-events').then(rows => {
      if (active) setEvents(rows);
    }).catch(error => {if (active) setError(String(error));});
    return () => {active = false;};
  }, [revision]);
  async function toggle(fence: Fence) {
    setBusy(fence.id);
    setError('');
    try {
      await api('/geofences/' + fence.id, 'PATCH', {enabled: !fence.enabled});
      onSaved();
    } catch (error) {
      setError(String(error));
    } finally {
      setBusy('');
    }
  }

  const selected = fences.find(fence => fence.id === editing);
  return <section className="table-card fence-manager" aria-label="Geofence management">
    <div>
      <div className="table-title"><h3>Workspace geofences</h3>{editable && <button onClick={() => setEditing('')}>New geofence</button>}</div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="fence-list">
        {fences.map(fence => <article key={fence.id}>
          <div><strong>{fence.name}</strong><small>{fence.enabled ? 'Enabled' : 'Disabled'} · {fence.dwell_seconds}s dwell</small></div>
          <div className="fence-actions">
            <button onClick={() => onLocate(fence)} aria-label={'Locate ' + fence.name}>Locate</button>
            {editable && <>
              <button onClick={() => setEditing(fence.id)} aria-label={'Edit ' + fence.name}>Edit</button>
              <button disabled={Boolean(busy)} onClick={() => void toggle(fence)} aria-label={(fence.enabled ? 'Disable ' : 'Enable ') + fence.name}>{fence.enabled ? 'Disable' : 'Enable'}</button>
            </>}
          </div>
        </article>)}
        {!fences.length && <p className="empty">No geofences yet.</p>}
      </div>
    </div>
    {editable && <FenceForm key={editing} fence={selected} vertices={vertices} onDraw={onDraw} onSaved={onSaved}/>}
    <div className="fence-events">
      <h3>Recent geofence events</h3>
      {events.length ? <ul>{events.slice(0, 15).map(event => <li key={event.id}>
        <span>{event.geofence_name} · {event.event_type}</span>
        <span>{deviceNames.get(event.device_id) ?? event.device_id}</span>
        <time dateTime={event.recorded_at}>{new Date(event.recorded_at).toISOString().replace('T', ' ').slice(0, 19)} UTC</time>
      </li>)}</ul> : <p className="empty">No recorded crossings or dwell events.</p>}
    </div>
  </section>;
}
