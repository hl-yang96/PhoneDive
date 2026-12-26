import Foundation
@main struct MirrorChecks {
    static func main() {
        for b in [CGRect(x:21,y:30,width:393,height:852),CGRect(x:-425,y:0,width:318,height:610)] {
            let g=MirrorGeometry(bounds:b)
            let s=[Int(g.output.width),Int(g.output.height)]
            for pt in [[0,0],[s[0]-1,s[1]-1],[s[0]/2,s[1]/2]] {
                let p=g.point(pt,s)!
                precondition(b.contains(p))
                precondition(Int((p.x-b.minX)*CGFloat(s[0])/b.width)==pt[0])
                precondition(Int((p.y-b.minY)*CGFloat(s[1])/b.height)==pt[1])
            }
            precondition(g.point([-1,0],s)==nil && g.point([0,s[1]],s)==nil && g.point([0,0],[4,4])==nil)
        }
        print("Mirror bounds, Retina coordinates and stale-size checks passed")
    }
}
