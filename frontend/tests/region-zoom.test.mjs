import test from 'node:test'
import assert from 'node:assert/strict'
import { zoomRectangle, zoomRectangleWithin, fitRegionZoom, zoomScroll } from '../src/renderer/src/components/regionZoomGeometry.ts'
test('modal selection stays within its content viewport',()=>{
  assert.deepEqual(zoomRectangleWithin({x:10,y:20},{x:900,y:800},{x:100,y:200,width:600,height:300}),{x:100,y:200,width:600,height:300})
  assert.equal(fitRegionZoom({x:100,y:200,width:80,height:40},1,{width:400,height:100}),2)
})
test('drag in any direction is clamped to the viewport',()=>{
  assert.deepEqual(zoomRectangle({x:400,y:300},{x:-20,y:900},{width:1280,height:800}),{x:0,y:300,width:400,height:500})
  assert.deepEqual(zoomRectangle({x:700,y:600},{x:100,y:120},{width:1280,height:800}),{x:100,y:120,width:600,height:480})
})
test('region fits both dimensions, rejects tiny/non-finite input and caps repeated zoom',()=>{
  const view={width:1280,height:800}
  assert.equal(fitRegionZoom({x:0,y:0,width:400,height:400},1,view),1.68)
  assert.equal(fitRegionZoom({x:0,y:0,width:50,height:50},2,view),4)
  assert.equal(fitRegionZoom({x:0,y:0,width:5,height:100},1,view),null)
  assert.equal(fitRegionZoom({x:0,y:0,width:NaN,height:100},1,view),null)
  assert.equal(fitRegionZoom({x:0,y:0,width:100,height:100},4,view),4)
})
test('selection anchor remains at target after zoom, including an already scrolled and zoomed page',()=>{
  assert.deepEqual(zoomScroll({x:650,y:400},{x:0,y:800},1,2,{x:640,y:400}),{x:660,y:2000})
  assert.deepEqual(zoomScroll({x:300,y:200},{x:660,y:2000},2,3,{x:640,y:400}),{x:800,y:2900})
})
