// Feature pages plug into the menu here; app.js reads featureTabs. Loaded before every feature file.
// Each entry: {key, order, icon, label, view:()=>html, click?:async(action,key,index,el)=>handled,
//              watch?:()=>void (called after every draw; start/stop your own polling by `tab`)}
// The main tabs come from baseTabs. Feature order controls the shortcuts inside Flow.
const featureTabs=[];
