// Static shell only: no credential storage, no device proxy, no analytics.
export default {
  async fetch(request, env) {
    if (!['GET','HEAD'].includes(request.method)) return new Response('Method not allowed',{status:405});
    const url=new URL(request.url);
    if(url.pathname==='/')url.pathname='/index.html';
    return env.ASSETS.fetch(new Request(url,request));
  }
};
