import {readFileSync,writeFileSync} from 'node:fs';
import {build} from 'esbuild';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {TOOL_SEO_DATA} from './toolSeoData.js';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
const result=await build({absWorkingDir:fileURLToPath(new URL('.',import.meta.url)),entryPoints:['ToolSeoSection.jsx'],bundle:true,platform:'node',external:['react'],write:false});
const mod={};
new Function('module','require',result.outputFiles[0].text)(mod,createRequire(import.meta.url));
for(const [toolKey,data] of Object.entries(TOOL_SEO_DATA)){
 const file=new URL('../website'+data.slug+'.html',import.meta.url);
 const src=readFileSync(file,'utf8');
 const escape=s=>s.replaceAll('&','&amp;').replaceAll('"','&quot;');
 const section=renderToStaticMarkup(React.createElement(mod.exports.default,{toolKey}));
 const slots=/<!-- tool-seo -->[\s\S]*?<!-- end-tool-seo -->/g;
 if(src.match(slots)?.length!==1)throw Error('Missing or duplicate slot '+toolKey);
 const html=src.replace(slots,()=>`<!-- tool-seo -->\n${section}\n<!-- end-tool-seo -->`)
 .replace(/<title>.*?<\/title>/,'<title>'+escape(data.title)+'</title>')
 .replace(/<meta content="[^"]*" (name="description"|property="og:description")\/>/g,'<meta content="'+escape(data.metaDescription)+'" $1/>')
 .replace(/<meta content="[^"]*" property="og:title"\/>/,'<meta content="'+escape(data.title)+'" property="og:title"/>');
 if(process.argv.includes('--check')){
  if(src!==html)throw Error('Stale tool page '+toolKey);
 }else writeFileSync(file,html);
}
