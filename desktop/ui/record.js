'use strict';
// Both windows get cumulative, confirmed results. Replaying a status is idempotent.
function renderRecord(wins=0,defeats=0){
  const total=wins+defeats;
  document.getElementById('games').textContent=total;
  document.getElementById('wins').textContent=wins;
  document.getElementById('rate').textContent=total?Math.round(1000*wins/total)/10+'%':'—';
}
