/* Match the managed workbench's real API, not the legacy room endpoint. */
module.exports=response=>{const url=new URL(response.url());return url.pathname==='/api/world'&&url.searchParams.get('room_id')==='retailui0001'&&response.status()===200;};
