const validProject = /^[a-z0-9]+(?:[-_][a-z0-9]+)*$/;
const repoMarker = /^\/repos\/mmcromero\/[A-Za-z0-9_.-]{1,100}\/contents\/\.portal-governanca\.json$/;
const validRepo = /^mmcromero\/[A-Za-z0-9_.-]{1,100}$/;

// The catalog reader can only list repositories owned by this account and read
// their existing Portal markers. It cannot consult issues, archives or mutations.
export function catalogReadFetch(fetchImpl) {
  return (input, options = {}) => {
    const url = new URL(input);
    const ownedList = url.pathname === '/user/repos' && url.searchParams.get('affiliation') === 'owner';
    if (url.origin !== 'https://api.github.com' || url.username || url.password || url.hash ||
        options.method !== 'GET' || !(ownedList || repoMarker.test(url.pathname))) {
      throw new Error('KANBAN_CATALOG_REQUEST_DENIED');
    }
    return fetchImpl(url,{...options,redirect:'error'});
  };
}

export function createKanbanCatalog({fixed,read,now=Date.now,ttlMs=60000}) {
  let cache=null, flight=null, fetchedAt=0;
  function merge(rows) {
    const counts = new Map(), byRepo = new Map();
    const eligible = rows.filter(r=>r?.markerStatus==='registered' && r.archived===false &&
      typeof r.projectId==='string' && validProject.test(r.projectId) &&
      typeof r.fullName==='string' && validRepo.test(r.fullName));
    for (const r of eligible) {
      counts.set(r.projectId,(counts.get(r.projectId)||0)+1);
      const repo=r.fullName.toLowerCase();byRepo.set(repo,(byRepo.get(repo)||0)+1);
    }
    const fixedIds=new Set(fixed.map(t=>t.projectId));
    const fixedRepos=new Set(fixed.map(t=>t.repository.toLowerCase()));
    const extra=eligible.filter(r=>counts.get(r.projectId)===1 && byRepo.get(r.fullName.toLowerCase())===1 &&
      !fixedIds.has(r.projectId) && !fixedRepos.has(r.fullName.toLowerCase())).map(r=>({
        projectId:r.projectId,repository:r.fullName,
        name:typeof r.projectName==='string'?r.projectName.slice(0,120):r.projectId
      }));
    return {targets:[...fixed,...extra],catalogUnavailable:rows.some(r=>r?.markerStatus==='unavailable')};
  }
  return {
    async list({refresh=false}={}) {
      if(flight)return flight;
      if(!refresh && cache && now()-fetchedAt<ttlMs)return cache;
      const task=(async()=>{
        try {
          const data=await read();
          if(data?.owner!=='mmcromero'||!Array.isArray(data.repositories))throw Error('CATALOG_INVALID');
          cache=merge(data.repositories);fetchedAt=now();return cache;
        } catch {
          // Never fall back to stale automatically discovered projects.
          cache=null;
          return {targets:fixed,catalogUnavailable:true};
        }
      })();
      flight=task;
      try{return await task;}finally{if(flight===task)flight=null;}
    }
  };
}
