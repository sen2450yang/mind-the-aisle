"use strict";
const Auditorium = (() => {
  const rows = "ABCD";
  function groups(show) {
    const result = [];
    for (let i = 0; i < rows.length; i++) {
      const row = show.plan[i];
      if (show.people * show.prices[i] > show.budget) continue;
      for (let start = 0; start <= row.length - show.people; start++) {
        const end = start + show.people;
        if (start < show.gap && end > show.gap) continue;
        if (!row.slice(start, end).includes("x")) {
          result.push(Array.from({length:show.people}, (_,j) => rows[i] + (start+j+1)));
        }
      }
    }
    return result;
  }
  function quote(show, seats) {
    const invalid = reason => ({ok:false, reason});
    if (!Array.isArray(seats)) return invalid("format");
    if (!seats.length) return groups(show).length ?
      invalid("missed_group") : {ok:true,reason:"no_fit"};
    if (seats.length !== show.people) return invalid("wrong_count");
    if (seats.some(x => typeof x!=="string" || !/^[A-D](?:[1-9]|10)$/.test(x))) return invalid("bad_label");
    const row = seats[0][0], i = rows.indexOf(row);
    if (seats.some(x => x[0]!==row)) return invalid("split_row");
    const ids = seats.map(x => Number(x.slice(1))).sort((a,b)=>a-b);
    if (!ids.every((x,j) => x===ids[0]+j)) return invalid("not_consecutive");
    if (ids[0]<=show.gap && ids.at(-1)>show.gap) return invalid("aisle");
    if (ids.some(n => show.plan[i][n-1]==="x")) return invalid("taken");
    const total = show.prices[i]*show.people;
    if (total>show.budget) return invalid("budget");
    const sorted = ids.map(n => row+n);
    return {ok:true,reason:"quoted",seats:sorted,total,preferred:groups(show)[0].join()===sorted.join()};
  }
  function inventory(show,mode) {
    if (mode==="groups") return {valid_groups:groups(show)};
    const seats = show.plan.flatMap((row,i) => Array.from(row,(c,j) =>
      ({id:rows[i]+(j+1),each:show.prices[i],open:c===".",bank:j<show.gap?"L":"R"})));
    if (mode==="ledger") return {seats};
    if (mode!=="compact") throw Error("Bad view");
    return {open_by_row:Array.from(rows,(row,i) => ({
      row, each:show.prices[i],
      open:seats.filter(s=>s.open && s.id[0]===row).map(s=>Number(s.id.slice(1)))
    }))};
  }
  return {groups,quote,inventory};
})();
if (typeof module !== "undefined") module.exports = Auditorium;
