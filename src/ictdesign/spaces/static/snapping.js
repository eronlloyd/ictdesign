/* Where a thing being dragged would stop, worked out on the page so that it keeps up with the pointer
 * however slow the connection. ictdesign.spaces.snapping gives this file and the places (`held`);
 * restingPlace picks one as spaces.placing.snap does, and tests/test_spaces_snapping.py holds the two
 * together. It judges nothing: what is wrong at a place, and what a drop does, is the library's to say.
 *
 * held.low, held.high   the corners of the space it can stand in, in mm along x and y
 * held.size             its size
 * held.step             the steps it goes by where nothing is near, from the nearer end
 * held.along            the axes it moves along: 0 is x, 1 is y. Along another it stays as it is given
 * held.targets          each [axis, at, rank, statement, why, low, high]; the last two are null for a
 *                       wall, a guide or the whole space
 *
 * restingPlace(held, x, y, reach) takes the low corner of the thing where it is held, and how near a
 * place must be to catch it. It answers {box: [x0, y0, x1, y1], why: [text], caught: [target or null,
 * along x and y]}. */
// eslint-disable-next-line no-unused-vars
function restingPlace(held, x, y, reach) {
  "use strict";
  const point = [x, y];
  const at = [x, y], why = [], caught = [null, null];
  for (const axis of held.along) {
    const along = point[axis], across = point[1 - axis];
    let best = null;
    for (const t of held.targets) {
      if (t[0] !== axis) continue;
      const off = Math.abs(t[1] - along);
      const far = t[5] === null ? 0 : Math.max(t[5] - across, across - t[6], 0);
      const order = [Math.floor(off + 0.5), t[2], far, t[3]];
      const differ = best ? order.findIndex((v, i) => v !== best.order[i]) : 0;
      if (!best || (differ >= 0 && order[differ] < best.order[differ])) best = { order, off, t };
    }
    if (best && best.off <= reach) {
      at[axis] = best.t[1];
      why.push(best.t[4]);
      caught[axis] = best.t;
      continue;
    }
    const most = Math.max(held.high[axis] - held.low[axis] - held.size[axis], 0);
    const from = Math.min(Math.max(along - held.low[axis], 0), most);
    const steps = (mm) => Math.round(mm / held.step) * held.step;
    at[axis] = held.low[axis] + (from <= most - from ? steps(from) : most - steps(most - from));
  }
  return { box: [at[0], at[1], at[0] + held.size[0], at[1] + held.size[1]], why, caught };
}
