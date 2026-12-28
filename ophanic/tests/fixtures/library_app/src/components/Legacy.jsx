import React from 'react';

export default class Legacy extends React.Component {
  render() {
    return <div title={this.props.title}>{this.props.body}</div>;
  }
}
