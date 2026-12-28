import React from 'react';
import { Button, MessageItem } from '../components';
import { Panel } from '../components/Panel';

export default function Page() {
  return (
    <Panel title="Home" onClose={() => {}}>
      <MessageItem message={{ id: '1', text: 'hi' }} />
      <Button label="Go" onPress={() => {}} />
    </Panel>
  );
}
