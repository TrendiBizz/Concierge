(function(){
  const root=document.querySelector('#search-workbench');
  if(!root)return;
  function node(parent,tag,text){
    const n=document.createElement(tag);
    n.textContent=text||'';
    parent.appendChild(n);
    return n;
  }
  function tool(name,intro){
    const d=node(root,'details');
    node(d,'summary',name);
    node(d,'p',intro);
    return d;
  }
  function field(d,title,type='text',value=''){
    const n=node(node(d,'label',title),type==='textarea'?'textarea':'input');
    if(type!=='textarea')n.type=type;
    n.value=value;
    if(type==='number'){n.min=0;n.max=100000000;n.required=true;n.step='any';}
    n.autocomplete='off';
    return n;
  }
  function live(d,compute){
    const out=node(d,'output');
    out.setAttribute('aria-live','polite');
    function run(){
      out.textContent=[...d.querySelectorAll('input')].every(x=>x.checkValidity())?compute():'Check the values above.';
    }
    d.addEventListener('input',run);
    run();
  }
  function scenario(title,intro,fields,calc){
    const d=tool(title,intro);
    const nums=fields.map(([name,val,max])=>{
      const input=field(d,name,'number',val);
      if(max!=null)input.max=max;
      return input;
    });
    live(d,()=>calc(...nums.map(x=>x.valueAsNumber)));
  }
  scenario('Estimate missed enquiries','Use the same period for all three figures. The estimate assumes every unanswered enquiry gets a reply.',
    [['Enquiries received',40],['Enquiries answered',30],['Typical booking rate (%)',25,100]],
    (a,b,c)=>b>a?'Answered cannot exceed received.':(a-b)+' unanswered enquiries. At that booking rate, about '+((a-b)*c/100).toFixed(1)+' potential bookings.');
  scenario('Estimate the value of better search results','Compare two click-through rates at a fixed number of impressions. These are scenarios, not a traffic forecast.',
    [['Impressions',1000],['Current CTR (%)',0.5,100],['Target CTR (%)',2,100],['Enquiry rate (%)',5,100]],
    (a,b,c,d)=>'Change of '+(a*(c-b)/100).toFixed(1)+' clicks and '+(a*(c-b)*d/10000).toFixed(1)+' enquiries per period.');
  const ai=tool('Check brand mentions in AI answers','Paste one public answer per line, including any source URLs. Use one engine and date at a time. This checks the supplied text only. Do not enter customer details.');
  const brand=field(ai,'Brand'),domain=field(ai,'Website domain'),answers=field(ai,'Answers','textarea');
  live(ai,()=>{
    const rows=answers.value.split(/\n/).filter(x=>x.trim());
    const needle=brand.value.toLowerCase().trim(),host=domain.value.toLowerCase().trim().replace(/^www\./,'');
    if(!rows.length||!needle||!host.includes('.'))return 'Enter a brand, domain and answer.';
    let mentions=0,links=0;
    for(const line of rows){
      const urls=line.match(/https?:\/\/[^\s)\]]+/gi)||[];
      if(line.replace(/https?:\/\/\S+/gi,'').toLowerCase().includes(needle))mentions++;
      if(urls.some(url=>{try{const h=new URL(url).hostname;return h===host||h.endsWith('.'+host);}catch{return false;}}))links++;
    }
    return 'Answers checked: '+rows.length+'. Brand text: '+mentions+'. Links to the domain: '+links+'. Check the context before counting an endorsement.';
  });
  function audit(title,intro,checks){
    const d=tool(title,intro);
    const boxes=checks.map(title=>field(d,title,'checkbox'));
    live(d,()=>boxes.filter(x=>x.checked).length+' of '+checks.length+' checks confirmed. '+(checks.find((_,i)=>!boxes[i].checked)||'Review the evidence again after changes.'));
  }
  audit('Diagnose a missing Google page','Check the exact URL in Search Console. Mark each statement only when you have evidence. A completed checklist does not establish inclusion.',
    ['Confirm that the page returns 200.','Check that robots.txt permits crawling.','Check the page for noindex.','Verify the preferred canonical URL.','Check the sitemap and an internal link.','Compare the indexed and live inspection results.']);
  audit('Review a Google Business Profile','Use the verified business account and check the public listing.',
    ['Check the trading name and business category.','Confirm the service area or address.','Test the phone and website links.','Update trading and holiday hours.','Check recent photos and unanswered reviews.']);
  audit('Audit the enquiry path','Follow a customer journey on a phone and a desktop.',
    ['Make the offer clear on the first screen.','Show pricing assumptions and limits.','Check the main action on mobile.','Remove unnecessary form fields.','Test validation and confirmation safely.','Check that a test enquiry reaches the team.']);
  const speed=tool('Read a website speed report','Enter mobile field data from PageSpeed Insights or Search Console for the same URL and period. This interprets supplied measurements and does not fetch the site.');
  const measures=[['Largest Contentful Paint (seconds)',2.5,4],['Interaction to Next Paint (milliseconds)',200,500],['Cumulative Layout Shift',0.1,0.25]].map(([label,good,poor])=>[field(speed,label,'number'),label,good,poor]);
  live(speed,()=>measures.map(([f,label,good,poor])=>label+' — '+(f.valueAsNumber<=good?'good':f.valueAsNumber<=poor?'needs improvement':'poor')).join('. '));
  const reply=tool('Draft a customer review reply','Choose the tone and enter a public topic, such as booking. Review the draft before using it. No reply is sent.');
  const tone=node(node(reply,'label','Review type'),'select');
  ['Positive','Mixed','Concern'].forEach(t=>tone.add(new Option(t,t)));
  const topic=field(reply,'Topic');
  live(reply,()=>{
    const t=topic.value.trim()||'your experience';
    return ['Thank you for telling us about '+t+'. We appreciate your feedback and hope to see you again.',
      'Thanks for sharing your thoughts on '+t+'. We’d welcome a private conversation about what we could improve.',
      'We’re sorry to hear about the issue with '+t+'. Please contact our team privately so we can look into it with you.'][tone.selectedIndex];
  });
})();
