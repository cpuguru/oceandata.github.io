(function () {
  var canvas = document.getElementById("sea");
  if (!canvas || !canvas.getContext) {
    return;
  }

  var ctx = canvas.getContext("2d");
  if (!ctx) {
    return;
  }

  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var dots = [];
  var width = 0;
  var height = 0;
  var running = false;
  var frameId = 0;

  function resize() {
    var rect = canvas.getBoundingClientRect();
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    width = Math.max(1, rect.width);
    height = Math.max(1, rect.height);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    var count = Math.round((width * height) / 16000);
    if (count < 16) {
      count = 16;
    }
    if (count > 64) {
      count = 64;
    }

    dots = [];
    var i;
    for (i = 0; i < count; i += 1) {
      dots.push({
        x: Math.random() * width,
        y: Math.random() * height,
        r: Math.random() * 1.5 + 0.35,
        a: Math.random() * 0.4 + 0.12,
        s: Math.random() * 0.22 + 0.04
      });
    }
  }

  function draw() {
    ctx.clearRect(0, 0, width, height);
    var i;
    for (i = 0; i < dots.length; i += 1) {
      var dot = dots[i];
      ctx.beginPath();
      ctx.fillStyle = "rgba(210, 255, 244," + dot.a.toFixed(3) + ")";
      ctx.arc(dot.x, dot.y, dot.r, 0, Math.PI * 2);
      ctx.fill();
      if (!reduce) {
        dot.y -= dot.s;
        if (dot.y < -4) {
          dot.y = height + 4;
        }
      }
    }
  }

  function frame() {
    draw();
    if (running) {
      frameId = window.requestAnimationFrame(frame);
    }
  }

  function start() {
    if (running) {
      return;
    }
    running = true;
    frameId = window.requestAnimationFrame(frame);
  }

  function stop() {
    running = false;
    window.cancelAnimationFrame(frameId);
  }

  resize();
  if (reduce || width < 2 || height < 2) {
    draw();
    return;
  }

  start();
  window.addEventListener("resize", function () {
    resize();
  });
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) {
      stop();
    } else {
      start();
    }
  });
})();
