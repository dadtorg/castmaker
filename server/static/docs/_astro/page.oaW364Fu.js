const N="modulepreload",I=function(e){return"/docs/"+e},k={},U=function(r,n,t){let a=Promise.resolve();if(n&&n.length>0){let d=function(s){return Promise.all(s.map(l=>Promise.resolve(l).then(f=>({status:"fulfilled",value:f}),f=>({status:"rejected",reason:f}))))};document.getElementsByTagName("link");const i=document.querySelector("meta[property=csp-nonce]"),u=i?.nonce||i?.getAttribute("nonce");a=d(n.map(s=>{if(s=I(s),s in k)return;k[s]=!0;const l=s.endsWith(".css"),f=l?'[rel="stylesheet"]':"";if(document.querySelector(`link[href="${s}"]${f}`))return;const m=document.createElement("link");if(m.rel=l?"stylesheet":N,l||(m.as="script"),m.crossOrigin="",m.href=s,u&&m.setAttribute("nonce",u),document.head.appendChild(m),l)return new Promise((M,O)=>{m.addEventListener("load",M),m.addEventListener("error",()=>O(new Error(`Unable to preload CSS for ${s}`)))})}))}function o(d){const i=new Event("vite:preloadError",{cancelable:!0});if(i.payload=d,window.dispatchEvent(i),!i.defaultPrevented)throw d}return a.then(d=>{for(const i of d||[])i.status==="rejected"&&o(i.reason);return r().catch(o)})},_={},L=new Set,p=new WeakSet;let y=!0,A,S=!1;function j(e){S||(S=!0,y??=!1,A??="hover",B(),R(),q(),H())}function B(){for(const e of["touchstart","mousedown"])document.addEventListener(e,r=>{g(r.target,"tap")&&b(r.target.href,{ignoreSlowConnection:!0})},{passive:!0})}function R(){let e;document.body.addEventListener("focusin",t=>{g(t.target,"hover")&&r(t)},{passive:!0}),document.body.addEventListener("focusout",n,{passive:!0}),w(()=>{for(const t of document.getElementsByTagName("a"))p.has(t)||g(t,"hover")&&(p.add(t),t.addEventListener("mouseenter",r,{passive:!0}),t.addEventListener("mouseleave",n,{passive:!0}))});function r(t){const a=t.target.href;e&&clearTimeout(e),e=setTimeout(()=>{b(a)},80)}function n(){e&&(clearTimeout(e),e=0)}}function q(){let e;w(()=>{for(const r of document.getElementsByTagName("a"))p.has(r)||g(r,"viewport")&&(p.add(r),e??=D(),e.observe(r))})}function D(){const e=new WeakMap;return new IntersectionObserver((r,n)=>{for(const t of r){const a=t.target,o=e.get(a);t.isIntersecting?(o&&clearTimeout(o),e.set(a,setTimeout(()=>{n.unobserve(a),e.delete(a),b(a.href)},300))):o&&(clearTimeout(o),e.delete(a))}})}function H(){w(()=>{for(const e of document.getElementsByTagName("a"))g(e,"load")&&b(e.href)})}function b(e,r){e=e.replace(/#.*/,"");const n=r?.ignoreSlowConnection??!1;if(V(e,n))if(L.add(e),document.createElement("link").relList?.supports?.("prefetch")&&r?.with!=="fetch"){const t=document.createElement("link");t.rel="prefetch",t.setAttribute("href",e),document.head.append(t)}else{const t=new Headers;for(const[a,o]of Object.entries(_))t.set(a,o);fetch(e,{priority:"low",headers:t})}}function V(e,r){if(!navigator.onLine||!r&&T())return!1;try{const n=new URL(e,location.href);return location.origin===n.origin&&(location.pathname!==n.pathname||location.search!==n.search)&&!L.has(e)}catch{}return!1}function g(e,r){if(e?.tagName!=="A")return!1;const n=e.dataset.astroPrefetch;return n==="false"?!1:r==="tap"&&(n!=null||y)&&T()?!0:n==null&&y||n===""?r===A:n===r}function T(){if("connection"in navigator){const e=navigator.connection;return e.saveData||/2g/.test(e.effectiveType)}return!1}function w(e){e();let r=!1;document.addEventListener("astro:page-load",()=>{if(!r){r=!0;return}e()})}const c=(...e)=>console.log("[astro-mermaid]",...e),C=(...e)=>console.error("[astro-mermaid]",...e),P=()=>document.querySelectorAll("pre.mermaid").length>0;let h=null;async function z(){return h||(c("Loading mermaid.js..."),h=U(()=>import("./mermaid.core.Dfk0Zjvl.js").then(e=>e.bq),[]).then(async({default:e})=>{const r=[];if(r&&r.length>0){c("Registering",r.length,"icon packs");const n=r.map(t=>t.icons?{name:t.name,icons:t.icons}:{name:t.name,loader:()=>fetch(t.url).then(a=>a.json())});await e.registerIconPacks(n)}return e}).catch(e=>{throw C("Failed to load mermaid:",e),h=null,e}),h)}const v={startOnLoad:!1,theme:"default"},F={light:"default",dark:"dark"};async function E(){c("Initializing mermaid diagrams...");const e=document.querySelectorAll("pre.mermaid");if(c("Found",e.length,"mermaid diagrams"),e.length===0)return;const r=await z();let n=v.theme;{const t=document.documentElement.getAttribute("data-theme"),a=document.body.getAttribute("data-theme");n=F[t||a]||v.theme,c("Using theme:",n,"from",t?"html":"body")}r.initialize({...v,theme:n,gitGraph:{mainBranchName:"main",showCommitLabel:!0,showBranches:!0,rotateCommitLabel:!0}});for(const t of e){if(t.hasAttribute("data-processed"))continue;t.hasAttribute("data-diagram")||t.setAttribute("data-diagram",t.textContent||"");const a=t.getAttribute("data-diagram")||"",o="mermaid-"+Math.random().toString(36).slice(2,11);c("Rendering diagram:",o);try{const d=document.getElementById(o);d&&d.remove();const{svg:i}=await r.render(o,a);t.innerHTML=i,t.setAttribute("data-processed","true"),c("Successfully rendered diagram:",o)}catch(d){C("Mermaid rendering error for diagram:",o,d);const i=document.createElement("div");i.style.cssText="color: red; padding: 1rem; border: 1px solid red; border-radius: 0.5rem;";const u=document.createElement("strong");u.textContent="Error rendering diagram:";const s=document.createElement("span");s.textContent=" "+(d.message||"Unknown error"),i.appendChild(u),i.appendChild(s),t.textContent="",t.appendChild(i),t.setAttribute("data-processed","true")}}}P()?(c("Mermaid diagrams detected on initial load"),E()):c("No mermaid diagrams found on initial load");{const e=new MutationObserver(r=>{for(const n of r)n.type==="attributes"&&n.attributeName==="data-theme"&&(document.querySelectorAll("pre.mermaid[data-processed]").forEach(t=>{t.removeAttribute("data-processed")}),E())});e.observe(document.documentElement,{attributes:!0,attributeFilter:["data-theme"]}),e.observe(document.body,{attributes:!0,attributeFilter:["data-theme"]})}document.addEventListener("astro:after-swap",()=>{c("View transition detected"),P()&&E()});const x=document.createElement("style");x.textContent=`
            /* Prevent layout shifts by setting minimum height */
            pre.mermaid {
              display: flex;
              justify-content: center;
              align-items: center;
              margin: 2rem 0;
              padding: 1rem;
              background-color: transparent;
              border: none;
              overflow: auto;
              min-height: 200px; /* Prevent layout shift */
              position: relative;
            }
            
            /* Loading state with skeleton loader */
            pre.mermaid:not([data-processed]) {
              background: linear-gradient(90deg, #f0f0f0 25%, #e0e0e0 50%, #f0f0f0 75%);
              background-size: 200% 100%;
              animation: shimmer 1.5s infinite;
            }
            
            /* Dark mode skeleton loader */
            [data-theme="dark"] pre.mermaid:not([data-processed]) {
              background: linear-gradient(90deg, #2a2a2a 25%, #3a3a3a 50%, #2a2a2a 75%);
              background-size: 200% 100%;
            }
            
            @keyframes shimmer {
              0% {
                background-position: -200% 0;
              }
              100% {
                background-position: 200% 0;
              }
            }
            
            /* Show processed diagrams with smooth transition */
            pre.mermaid[data-processed] {
              animation: none;
              background: transparent;
              min-height: auto; /* Allow natural height after render */
            }
            
            /* Ensure responsive sizing for mermaid SVGs */
            pre.mermaid svg {
              max-width: 100%;
              height: auto;
            }
            
            /* Optional: Add subtle background for better visibility */
            @media (prefers-color-scheme: dark) {
              pre.mermaid[data-processed] {
                background-color: rgba(255, 255, 255, 0.02);
                border-radius: 0.5rem;
              }
            }
            
            @media (prefers-color-scheme: light) {
              pre.mermaid[data-processed] {
                background-color: rgba(0, 0, 0, 0.02);
                border-radius: 0.5rem;
              }
            }
            
            /* Respect user's color scheme preference */
            [data-theme="dark"] pre.mermaid[data-processed] {
              background-color: rgba(255, 255, 255, 0.02);
              border-radius: 0.5rem;
            }
            
            [data-theme="light"] pre.mermaid[data-processed] {
              background-color: rgba(0, 0, 0, 0.02);
              border-radius: 0.5rem;
            }
          `;document.head.appendChild(x);j();export{U as _};
