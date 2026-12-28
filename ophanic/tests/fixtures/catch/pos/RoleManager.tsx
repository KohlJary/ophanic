import { useEffect, useState } from 'react';
import { listRoles, Role } from '../../api/roles';

export function RoleManager({ serverId }: { serverId: string }) {
  const [roles, setRoles] = useState<Role[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  useEffect(() => { listRoles(serverId).then(setRoles); }, [serverId]);
  const role = roles.find((r) => r.id === selected);
  return (
    <div className="role-manager">
      <aside>
        <ul>
          {roles.map((r) => (
            <li key={r.id}><button onClick={() => setSelected(r.id)}>{r.name}</button></li>
          ))}
        </ul>
        <button>New role</button>
      </aside>
      <main>
        {role ? (
          <label>Name <input defaultValue={role.name} /></label>
        ) : <span>Pick a role</span>}
      </main>
    </div>
  );
}
