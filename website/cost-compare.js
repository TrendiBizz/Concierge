(function(){
  const root=document.getElementById('plan-compare');
  if(!root)return;
  const fields=[...root.querySelectorAll('input')];
  const result=root.querySelector('output');
  function update(){
    if(fields.some(n=>!n.checkValidity()||!Number.isFinite(n.valueAsNumber))){
      result.textContent='Enter a valid non-negative amount in each field.';
      return;
    }
    const [minutes,base,included,rate,extras]=fields.map(n=>n.valueAsNumber);
    const other=base+Math.max(0,minutes-included)*rate;
    result.textContent='Alternative monthly cost USD '+other.toFixed(2)+'. Trendi including your estimated extras USD '+(199+extras).toFixed(2)+'.';
  }
  root.addEventListener('input',update);
  update();
})();
