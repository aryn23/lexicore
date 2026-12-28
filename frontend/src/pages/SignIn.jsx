import { useState } from 'react'
import { post } from '../api'
import { Form } from '../ui'

export default function SignIn({ enter }) {
  const [fresh, setFresh] = useState(false)
  const email = ['email', 'Email', 'email', { required: true, wide: true, auto: 'username' }]
  return <div className="auth">
    <aside>
      <span className="brand">LexiCore</span>
      <h1>Every answer points to the page it came from.</h1>
      <p>Research Indian judgments and statutes, read case files closely, and run the firm’s matters in one place. LexiCore quotes its sources and says so when it has none. An advocate decides what the material means.</p>
    </aside>
    <section>
      <h2 style={{ fontSize: 'var(--t3)' }}>{fresh ? 'Set up your firm' : 'Sign in'}</h2>
      {fresh
        ? <Form key="r" label="Create firm" submit={(v) => post('/auth/register', v)} onDone={(d) => d && enter(d)} fields={[['firm_name', 'Firm name', 'text', { required: true, wide: true, min: 2 }], ['full_name', 'Your name', 'text', { required: true, min: 2, auto: 'name' }], ['city', 'City', 'text', {}], email, ['password', 'Password, at least 10 characters', 'password', { required: true, min: 10, wide: true, auto: 'new-password' }]]} />
        : <Form key="l" label="Sign in" submit={(v) => post('/auth/login', v)} onDone={(d) => d && enter(d)} fields={[email, ['password', 'Password', 'password', { required: true, wide: true, auto: 'current-password' }]]} />}
      <p className="muted">{fresh ? 'Already have an account?' : 'New to LexiCore?'} <button className="link" onClick={() => setFresh(!fresh)}>{fresh ? 'Sign in' : 'Set up a firm'}</button></p>
    </section>
  </div>
}
