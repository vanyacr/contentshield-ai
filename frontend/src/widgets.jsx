import React, { useState } from 'react';

export function Comparison({ before, after }) {
  const [position, setPosition] = useState(50);
  return <div className="comparison-control">
    <div className="slider-frame" style={{ '--split': position + '%' }}>
      <img src={after} alt="Processed image with detected faces blurred" />
      <img className="slider-original" src={before} alt="Original image" />
      <span className="slider-line" aria-hidden="true" />
      <span className="slider-label left">Original</span><span className="slider-label right">Processed</span>
    </div>
    <label className="slider-input">Comparison position
      <input type="range" min="0" max="100" value={position} onChange={(event) => setPosition(Number(event.target.value))} />
    </label>
  </div>;
}
