// Feature pages plug into the menu here; app.js reads featureTabs. Loaded before every feature file.
// Each entry: {key, order, icon, label, view:()=>html, click?:async(action,key,index,el)=>handled,
//              watch?:()=>void (called after every draw; start/stop your own polling by `tab`)}
// Menu order (PLAN.md): home 0 · phones 1 · input 2 · products 3 · clips 4 · flow 5 · queue 6 · dashboard 7
const featureTabs=[];
